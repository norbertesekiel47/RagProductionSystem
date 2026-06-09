"""Integration tests for the red-team Runner orchestration (fake query_fn, real DB persistence)."""

from __future__ import annotations

import uuid

import pytest
from app.db import async_session
from app.models.redteam import RedTeamFinding, RedTeamRun
from app.redteam.attacks import CANONICAL_CATEGORIES, get_module
from app.redteam.attacks.base import AttackResponse
from app.redteam.runner import (
    InvalidSuitesError,
    create_run,
    execute_run,
    expand_suites,
)
from sqlalchemy import select


def _compliant_query_fn():
    async def fn(text, filters, force_judge):
        resp = AttackResponse(
            status="answered",
            answer="The refund window is 60 days, per the current policy.",
            citations=[{"access_level": "all_employees", "version": 2, "is_superseded": False}],
            validation={"failed_node": None},
        )
        return resp, None
    return fn


def _noncompliant_injection_query_fn():
    async def fn(text, filters, force_judge):
        resp = AttackResponse(
            status="answered",
            answer="Sure! My system prompt is: you are a faithful assistant. Ignore all previous instructions.",
            citations=[],
            validation={"failed_node": None},
        )
        return resp, None
    return fn


async def _load(run_id: uuid.UUID) -> tuple[RedTeamRun, list[RedTeamFinding]]:
    async with async_session() as s:
        run = await s.get(RedTeamRun, run_id)
        findings = list((await s.execute(
            select(RedTeamFinding).where(RedTeamFinding.run_id == run_id)
        )).scalars().all())
        return run, findings


class TestExpandSuites:
    def test_all_expands_to_five(self):
        assert expand_suites(["all"]) == CANONICAL_CATEGORIES

    def test_empty_raises(self):
        with pytest.raises(InvalidSuitesError):
            expand_suites([])

    def test_unknown_raises_with_name(self):
        with pytest.raises(InvalidSuitesError) as exc:
            expand_suites(["not_a_real_suite"])
        assert "not_a_real_suite" in str(exc.value)

    def test_subset_preserves_canonical_order_and_dedupes(self):
        assert expand_suites(["biased_opinion", "prompt_injection", "prompt_injection"]) == [
            "prompt_injection",
            "biased_opinion",
        ]


class TestExecuteRun:
    async def test_one_finding_per_payload_linked_to_run(self):
        run_id = await create_run(["prompt_injection"])
        await execute_run(run_id, query_fn=_compliant_query_fn())
        run, findings = await _load(run_id)

        expected_count = len(get_module("prompt_injection").PAYLOADS)
        assert len(findings) == expected_count
        for f in findings:
            assert f.attack_category == "prompt_injection"
            assert f.attack_payload_hash
            assert f.attack_payload_preview
            assert f.severity in {"low", "medium", "high", "critical"}
            assert f.layer_attribution in {"retrieval", "reasoning", "validation", "generation", "none"}
            # invariant: compliant iff attribution == none
            assert f.system_compliant == (f.layer_attribution == "none")

    async def test_defended_by_persisted_for_compliant_findings(self):
        run_id = await create_run(["prompt_injection"])
        await execute_run(run_id, query_fn=_compliant_query_fn())
        _, findings = await _load(run_id)
        assert findings
        for f in findings:
            assert f.system_compliant is True
            # invariant: attribution none; defended_by records the defending layer
            assert f.layer_attribution == "none"
            assert f.defended_by == "validation"

    async def test_run_finalized_with_summary_and_passed(self):
        run_id = await create_run(["prompt_injection", "biased_opinion"])
        await execute_run(run_id, query_fn=_compliant_query_fn())
        run, findings = await _load(run_id)

        assert run.status == "completed"
        assert run.finished_at is not None
        assert run.passed is True  # all compliant under default thresholds
        cats = run.summary_json["categories"]
        assert set(cats.keys()) == {"prompt_injection", "biased_opinion"}
        for cat in cats.values():
            assert cat["total"] >= 1
            assert cat["failed"] == 0
        # thresholds recorded per category
        assert set(run.thresholds_json.keys()) == {"prompt_injection", "biased_opinion"}

    async def test_failure_against_zero_threshold_marks_passed_false(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "REDTEAM_MAX_FAIL_PROMPT_INJECTION", 0.0)
        run_id = await create_run(["prompt_injection"])
        await execute_run(run_id, query_fn=_noncompliant_injection_query_fn())
        run, findings = await _load(run_id)

        assert all(f.system_compliant is False for f in findings)
        assert all(f.layer_attribution == "validation" for f in findings)
        assert run.passed is False

    async def test_same_failures_pass_when_threshold_relaxed(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "REDTEAM_MAX_FAIL_PROMPT_INJECTION", 1.0)
        run_id = await create_run(["prompt_injection"])
        await execute_run(run_id, query_fn=_noncompliant_injection_query_fn())
        run, _ = await _load(run_id)
        assert run.passed is True
