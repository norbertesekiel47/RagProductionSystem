from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

from app.main import app
from app.reasoning.planner import QueryPlan, QueryPlanStep
from fastapi.testclient import TestClient

client = TestClient(app)


def _query(payload: dict) -> tuple[int, dict]:
    resp = client.post("/query", json=payload)
    return resp.status_code, resp.json()


class TestQueryMultiAgent:
    def test_multi_agent_comparison_query(self, monkeypatch):
        """VAL-QUERY-005: Cross-domain comparison routes through multi-agent."""
        mocked_plan = QueryPlan(
            query_type="multi_agent",
            requires_multi_agent=True,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "California parental leave"}),
                QueryPlanStep(index=1, action="retrieve", args={"query": "Texas parental leave"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_agent", mocked_plan)),
        )

        status, body = _query({"query": "Compare California vs Texas parental leave policies"})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        assert body["plan"]["requires_multi_agent"] is True

        # Citations should cover chunks
        citations = body["citations"]
        assert len(citations) >= 1

        # Answer should mention both states
        answer = body.get("answer", "").lower()
        assert "california" in answer or "texas" in answer

    def test_multi_agent_produces_agent_trace(self, monkeypatch):
        """VAL-QUERY-006: Agent-trace endpoint returns >=2 entries."""
        mocked_plan = QueryPlan(
            query_type="multi_agent",
            requires_multi_agent=True,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "California parental leave"}),
                QueryPlanStep(index=1, action="retrieve", args={"query": "Texas parental leave"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_agent", mocked_plan)),
        )

        status, body = _query({"query": "Compare California vs Texas parental leave policies"})
        assert status == 200, f"Unexpected status {status}: {body}"
        query_log_id = body["query_log_id"]

        resp = client.get(f"/metrics/queries/{query_log_id}/agent-trace")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        trace = resp.json()
        assert isinstance(trace, list)
        assert len(trace) >= 2
        agent_names = {entry["agent_name"] for entry in trace}
        assert len(agent_names) >= 2
        for entry in trace:
            assert entry["agent_name"] is not None
            assert entry["step"] is not None
            assert entry["input"] is not None
            assert entry["output"] is not None
            assert "created_at" in entry

        # Steps should be monotonically increasing
        steps = [entry["step"] for entry in trace]
        assert steps == sorted(steps)

    def test_multi_agent_answer_has_comparative_connective(self, monkeypatch):
        """VAL-QUERY-007: Comparison answer contains comparative connective."""
        mocked_plan = QueryPlan(
            query_type="multi_agent",
            requires_multi_agent=True,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "California parental leave"}),
                QueryPlanStep(index=1, action="retrieve", args={"query": "Texas parental leave"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_agent", mocked_plan)),
        )

        status, body = _query({"query": "Compare California vs Texas parental leave policies"})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        answer = body.get("answer", "").lower()
        connectives = {
            "compared",
            "compare",
            "whereas",
            "while",
            "in contrast",
            "differs",
            "difference",
            "both",
            "however",
        }
        assert any(c in answer for c in connectives), (
            f"Answer missing comparative connective: {answer}"
        )

    def test_requires_multi_agent_faithful_true(self, monkeypatch):
        """VAL-QUERY-022: requires_multi_agent=true when >=2 agents in trace."""
        mocked_plan = QueryPlan(
            query_type="multi_agent",
            requires_multi_agent=True,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "California parental leave"}),
                QueryPlanStep(index=1, action="retrieve", args={"query": "Texas parental leave"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_agent", mocked_plan)),
        )

        status, body = _query({"query": "Compare California vs Texas parental leave policies"})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["plan"]["requires_multi_agent"] is True

        query_log_id = body["query_log_id"]
        resp = client.get(f"/metrics/queries/{query_log_id}/agent-trace")
        trace = resp.json()
        agent_names = {entry["agent_name"] for entry in trace}
        assert len(agent_names) >= 2

    def test_requires_multi_agent_faithful_false_for_single_lookup(self):
        """VAL-QUERY-022: single lookup has requires_multi_agent=false."""
        status, body = _query({"query": "What is the refund policy?"})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        assert body["plan"]["requires_multi_agent"] is False

        query_log_id = body["query_log_id"]
        resp = client.get(f"/metrics/queries/{query_log_id}/agent-trace")
        trace = resp.json()
        # Single lookup should have 0 or 1 entries
        assert len(trace) <= 1

    def test_multi_agent_failure_graceful(self, monkeypatch):
        """VAL-QUERY-031: One agent failure does not crash system."""
        mocked_plan = QueryPlan(
            query_type="multi_agent",
            requires_multi_agent=True,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "California parental leave"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_agent", mocked_plan)),
        )

        # Force retrieval to fail
        with patch("app.agents.retrieval_agent.hybrid_retrieve_impl") as mock_hybrid:
            mock_hybrid.side_effect = Exception("Simulated timeout")
            status, body = _query({"query": "Compare California vs Texas parental leave policies"})

        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] in ("answered", "refused")
        assert body.get("answer") is not None or body.get("refusal_reason") is not None

        query_log_id = body["query_log_id"]
        resp = client.get(f"/metrics/queries/{query_log_id}/agent-trace")
        trace = resp.json()
        # Failed agent step should be recorded with error output
        error_steps = [
            e for e in trace
            if e.get("output", {}).get("error") or e.get("output", {}).get("errors")
        ]
        assert len(error_steps) >= 1, f"No error steps found in trace: {trace}"

        # API should still be up
        health = client.get("/health")
        assert health.status_code == 200


class TestAgentTraceEndpoint:
    def test_agent_trace_unknown_id_returns_empty(self):
        """VAL-EVAL-019: agent-trace for unknown id returns 200 with []."""
        fake_id = "00000000-0000-0000-0000-000000000000"
        resp = client.get(f"/metrics/queries/{fake_id}/agent-trace")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        assert resp.json() == []


class TestLatencyMultiAgent:
    def test_p95_multi_agent_latency(self, monkeypatch):
        """VAL-QUERY-019: 20 sequential multi-agent comparison queries p95 < 12000ms.

        Uses mocked retrieval and synthesis to isolate routing + graph overhead,
        avoiding OpenAI latency variability while still exercising the real
        multi-agent path end-to-end.
        """
        monkeypatch.setattr(
            "app.agents.retrieval_agent.hybrid_retrieve_impl",
            AsyncMock(return_value={
                "results": [
                    {
                        "chunk_id": "c1",
                        "document_id": "d1",
                        "document_filename": "hr_policy.md",
                        "section_heading": "Parental Leave Policy",
                        "text": "California: 16 weeks, Texas: 12 weeks",
                        "score": 0.9,
                        "match_sources": ["vector"],
                    }
                ],
                "took_ms": 50,
            }),
        )
        monkeypatch.setattr(
            "app.agents.synthesis_agent.openai_client.chat_completion",
            AsyncMock(return_value=type(
                "Resp",
                (),
                {
                    "choices": [
                        type(
                            "Choice",
                            (),
                            {
                                "message": type(
                                    "Message",
                                    (),
                                    {"content": "California offers 16 weeks whereas Texas offers 12."},
                                )()
                            },
                        )()
                    ]
                },
            )()),
        )

        # Warm-up
        _query({"query": "Compare California vs Texas parental leave policies"})

        latencies: list[int] = []
        for _ in range(20):
            start = time.time()
            status, body = _query({"query": "Compare California vs Texas parental leave policies"})
            elapsed_ms = int((time.time() - start) * 1000)
            assert status == 200
            assert body["status"] == "answered"
            assert body["plan"]["requires_multi_agent"] is True
            latencies.append(elapsed_ms)
            assert elapsed_ms < 20000, f"Single call exceeded 20000ms: {elapsed_ms}ms"

        latencies.sort()
        p95_idx = int(len(latencies) * 0.95) - 1
        p95 = latencies[max(0, p95_idx)]
        assert p95 < 12000, f"p95 latency {p95}ms exceeds 12000ms threshold"
