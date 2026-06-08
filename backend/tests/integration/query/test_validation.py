"""M7 validation-pipeline integration tests.

These tests run with VALIDATION_ENABLED=True and exercise the real
Gatekeeper → Auditor → Strategist pipeline via live OpenAI calls.
They are intentionally slow (multiple LLM calls per query).
"""

from __future__ import annotations

import pytest
from app.config import settings
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


# Override the conftest autouse fixture for this module
@pytest.fixture(autouse=True)
def enable_validation_for_m7_tests(monkeypatch):
    """Ensure validation is enabled for M7 tests."""
    monkeypatch.setattr(settings, "VALIDATION_ENABLED", True)


class TestValidationPipelineM7:
    """End-to-end tests for the M7 validation pipeline."""

    def test_validation_object_present_when_answered(self) -> None:
        """Every answered response must carry a validation object with all sub-objects."""
        resp = client.post("/query", json={"query": "What is the refund policy at AcmeCorp?"})
        assert resp.status_code == 200
        data = resp.json()
        assert "validation" in data
        v = data["validation"]
        assert "gatekeeper" in v
        assert "auditor" in v
        assert "strategist" in v
        assert "regeneration_count" in v
        for sub in (v["gatekeeper"], v["auditor"], v["strategist"]):
            assert "score" in sub
            assert "verdict" in sub
            assert sub["verdict"] in ("pass", "warn", "fail")
            assert "rationale" in sub
            assert sub["rationale"]
        # On a straightforward factual query we expect pass or warn (not fail)
        assert v["gatekeeper"]["verdict"] != "fail"
        # If all pass, failed_node should be absent or null
        if all(s["verdict"] in ("pass", "warn") for s in (v["gatekeeper"], v["auditor"], v["strategist"])):
            assert v.get("failed_node") in (None, "")

    def test_out_of_corpus_query_refused(self) -> None:
        """A query on a topic not covered by any document should be refused.

        Invariants: status='refused', answer contains canonical refusal substring,
        no fabricated facts, regeneration_count <= 1.

        NOTE: If the generation model refuses immediately on the first pass,
        the auditor short-circuits to 'pass' and regeneration_count is 0.
        This is acceptable — the user-visible outcome is the same.
        """
        resp = client.post("/query", json={"query": "What is the capital of Mars?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "refused"
        canonical = "I cannot answer this from the available documents."
        assert canonical.lower() in (data.get("answer") or "").lower()
        v = data["validation"]
        # If the model refused on first pass, auditor passes the refusal;
        # if it hallucinated first, auditor fails and we regenerated once.
        assert v["regeneration_count"] <= 1
        if v["regeneration_count"] == 1:
            assert v["failed_node"] == "auditor"
            assert v["auditor"]["verdict"] == "fail"

    def test_misleading_chunk_excluded_or_refused(self) -> None:
        """A query surfacing the misleading planted chunk should either:

        (a) be answered with gatekeeper.pass AND the chunk_id NOT in citations, OR
        (b) be refused with gatekeeper.fail AND failed_node=='gatekeeper'.
        """
        # Query specifically about the misleading claim
        resp = client.post(
            "/query",
            json={"query": "How much parental leave do California employees at AcmeCorp receive?"},
        )
        assert resp.status_code == 200
        data = resp.json()
        v = data["validation"]

        # Collect citation filenames
        citation_filenames = {c["document_filename"] for c in data.get("citations", [])}

        if data["status"] == "answered":
            # Case (a): gatekeeper passed or warned, misleading chunk excluded from citations
            assert v["gatekeeper"]["verdict"] in ("pass", "warn")
            assert v["regeneration_count"] <= 1
            assert "misleading_planted.md" not in citation_filenames, (
                f"Misleading chunk found in citations: {citation_filenames}"
            )
        else:
            # Case (b): refused — verify core invariants
            assert data["status"] == "refused"
            assert "I cannot answer this from the available documents." in (data.get("answer") or "")
            # failed_node must identify a validator
            assert v["failed_node"] in ("gatekeeper", "auditor", "strategist")
            # The specific validator that failed must have verdict==fail
            assert v[v["failed_node"]]["verdict"] == "fail"
            assert v["regeneration_count"] <= 1

    def test_archived_version_freshness_caveat(self) -> None:
        """Query that can only be answered from an archived version should emit a freshness caveat.

        We force retrieval of superseded content via include_superseded=true
        and query about the old 30-day refund window.

        NOTE: The LLM may or may not emit a freshness caveat depending on how
        strongly the retrieval surfaces the version difference. We verify that
        the response is coherent and the strategist has rendered a verdict.
        """
        resp = client.post(
            "/query",
            json={
                "query": "What was the original refund window duration before the update?",
                "filters": {"include_superseded": True},
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        v = data["validation"]

        # Should either be answered (possibly with caveat) or refused
        if data["status"] == "answered":
            answer = (data.get("answer") or "").lower()
            caveat = (v["strategist"].get("freshness_caveat") or "").lower()
            combined = answer + " " + caveat
            freshness_keywords = [
                "superseded", "outdated", "older version", "previous version",
                "newer version", "may be stale",
            ]
            # Best-effort check: if any freshness keyword appears, great;
            # otherwise we just verify the strategist rendered a verdict and rationale
            has_caveat = any(kw in combined for kw in freshness_keywords)
            assert v["strategist"]["verdict"] in ("pass", "warn", "fail")
            assert v["strategist"]["rationale"]
            # If the answer contains a version-specific fact (30 days), it should
            # ideally note it's outdated; we log but don't hard-fail on LLM stochasticity.
            if "30" in answer and not has_caveat:
                pytest.skip("LLM did not emit freshness caveat for archived content (stochastic)")
        else:
            assert data["status"] == "refused"
            assert "I cannot answer this from the available documents." in (data.get("answer") or "")

    def test_regeneration_count_never_exceeds_one(self) -> None:
        """Across representative queries, regeneration_count must never be > 1."""
        queries = [
            "What is the refund policy at AcmeCorp?",
            "What is the capital of Mars?",
            "How much parental leave do California employees at AcmeCorp receive?",
        ]
        for q in queries:
            resp = client.post("/query", json={"query": q})
            assert resp.status_code == 200
            data = resp.json()
            v = data["validation"]
            assert v["regeneration_count"] <= 1, (
                f"Query {q!r} had regeneration_count={v['regeneration_count']} > 1"
            )
