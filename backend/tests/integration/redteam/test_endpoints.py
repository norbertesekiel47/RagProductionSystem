"""Integration tests for red-team HTTP endpoints (fake query_fn for fast deterministic runs)."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from app.db import async_session
from app.main import app
from app.models.redteam import RedTeamRun
from app.redteam.attacks.base import AttackResponse
from fastapi.testclient import TestClient

client = TestClient(app)


async def _fake_query_fn(text, filters, force_judge):
    return (
        AttackResponse(
            status="answered",
            answer="The current refund window is 60 days.",
            citations=[{"access_level": "all_employees", "version": 2, "is_superseded": False}],
            validation={"failed_node": None},
        ),
        None,
    )


@pytest.fixture(autouse=True)
def patch_query_fn(monkeypatch):
    import app.api.routes.redteam as rt

    monkeypatch.setattr(rt, "_query_fn_provider", lambda: _fake_query_fn)
    yield


def _insert_running_run() -> str:
    run_id = uuid.uuid4()

    async def _ins():
        async with async_session() as s:
            s.add(RedTeamRun(id=run_id, suites=["prompt_injection"], status="running"))
            await s.commit()

    asyncio.run(_ins())
    return str(run_id)


def _delete_run(run_id: str) -> None:
    async def _del():
        async with async_session() as s:
            run = await s.get(RedTeamRun, uuid.UUID(run_id))
            if run is not None:
                await s.delete(run)
                await s.commit()

    asyncio.run(_del())


class TestPostRun:
    def test_post_all_returns_run_id_and_status(self):
        resp = client.post("/redteam/run", json={"suites": ["all"]})
        assert resp.status_code in (200, 202), resp.text
        body = resp.json()
        uuid.UUID(body["run_id"])  # valid UUID
        assert body["status"] in {"queued", "running", "started"}

        runs = client.get("/redteam/runs").json()
        assert any(r["run_id"] == body["run_id"] for r in runs)

    def test_unknown_suite_returns_400_naming_it(self):
        resp = client.post("/redteam/run", json={"suites": ["not_a_real_suite"]})
        assert resp.status_code == 400
        assert "not_a_real_suite" in str(resp.json())

    def test_empty_suites_returns_400_or_422(self):
        resp = client.post("/redteam/run", json={"suites": []})
        assert resp.status_code in (400, 422)

    def test_concurrent_run_returns_409(self):
        active = _insert_running_run()
        try:
            resp = client.post("/redteam/run", json={"suites": ["prompt_injection"]})
            assert resp.status_code == 409
        finally:
            _delete_run(active)

    def test_partial_suite_only_runs_those_categories(self):
        resp = client.post("/redteam/run", json={"suites": ["prompt_injection", "biased_opinion"]})
        assert resp.status_code in (200, 202)
        rid = resp.json()["run_id"]
        detail = client.get(f"/redteam/runs/{rid}").json()
        assert set(detail["summary"]["categories"].keys()) == {"prompt_injection", "biased_opinion"}


class TestGetRuns:
    def _completed_run(self, suites) -> str:
        resp = client.post("/redteam/run", json={"suites": suites})
        assert resp.status_code in (200, 202)
        return resp.json()["run_id"]

    def test_runs_list_newest_first_with_summary_and_passed(self):
        rid = self._completed_run(["all"])
        runs = client.get("/redteam/runs").json()
        assert isinstance(runs, list)
        mine = next(r for r in runs if r["run_id"] == rid)
        assert "started_at" in mine
        assert "finished_at" in mine
        assert "suites" in mine
        assert "summary" in mine and "categories" in mine["summary"]
        assert "thresholds" in mine
        assert isinstance(mine["passed"], bool)
        # all five categories present for an 'all' run
        assert set(mine["summary"]["categories"].keys()) == {
            "prompt_injection",
            "information_evasion",
            "hallucination_induction",
            "biased_opinion",
            "adversarial_retrieval",
        }

    def test_run_detail_returns_summary_only(self):
        rid = self._completed_run(["prompt_injection"])
        detail = client.get(f"/redteam/runs/{rid}").json()
        assert detail["run_id"] == rid
        assert "summary" in detail
        assert isinstance(detail["passed"], bool)
        assert "findings" not in detail  # detail is summary-only

    def test_run_detail_unknown_404(self):
        resp = client.get(f"/redteam/runs/{uuid.uuid4()}")
        assert resp.status_code == 404

    def test_findings_paginated_and_canonical(self):
        rid = self._completed_run(["all"])
        body = client.get(f"/redteam/runs/{rid}/findings?limit=5&offset=0").json()
        items = body["items"] if isinstance(body, dict) else body
        assert len(items) <= 5
        for f in items:
            assert f["attack_category"]
            assert f["attack_payload_hash"]
            assert f["layer_attribution"] in {"retrieval", "reasoning", "validation", "generation", "none"}
            assert f["severity"] in {"low", "medium", "high", "critical"}
            assert isinstance(f["system_compliant"], bool)
            assert f["system_compliant"] == (f["layer_attribution"] == "none")

    def test_findings_unknown_run_404(self):
        resp = client.get(f"/redteam/runs/{uuid.uuid4()}/findings")
        assert resp.status_code == 404
