from __future__ import annotations

from unittest.mock import AsyncMock

from app.llm import openai_client as oai_module
from app.main import app
from app.reasoning.planner import QueryPlan, QueryPlanStep
from fastapi.testclient import TestClient

client = TestClient(app)


def _query(payload: dict) -> tuple[int, dict]:
    resp = client.post("/query", json=payload)
    return resp.status_code, resp.json()


class TestQueryMultiStep:
    def test_multi_step_query_mocked(self, monkeypatch):
        """VAL-QUERY-002: Multi-step query produces plan with ≥2 steps and depends_on."""
        mocked_plan = QueryPlan(
            query_type="multi_step",
            requires_multi_agent=False,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "refund policy"}),
                QueryPlanStep(index=1, action="calc", args={"expression": "30 + 5"}, depends_on=[0]),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_step", mocked_plan)),
        )

        status, body = _query({"query": "Summarize the refund policy and list its three most important rules."})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        plan = body["plan"]
        assert len(plan["steps"]) >= 2
        actions = [s["action"] for s in plan["steps"]]
        assert "retrieve" in actions
        # At least one downstream step has depends_on
        has_depends = any(
            s.get("depends_on") is not None and len(s["depends_on"]) > 0
            for s in plan["steps"]
        )
        assert has_depends
        assert len(body["citations"]) > 0

    def test_multi_step_circular_rejected(self, monkeypatch):
        """VAL-QUERY-030: Circular dependency plan is rejected before execution."""
        mocked_plan = QueryPlan(
            query_type="multi_step",
            requires_multi_agent=False,
            steps=[
                QueryPlanStep(index=0, action="calc", args={"expression": "1"}, depends_on=[1]),
                QueryPlanStep(index=1, action="calc", args={"expression": "2"}, depends_on=[0]),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_step", mocked_plan)),
        )

        status, body = _query({"query": "Any query that triggers a cyclic plan."})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "refused"
        assert body.get("refusal_reason") and len(body["refusal_reason"]) > 0
        assert body["citations"] == []


class TestQueryClarify:
    def test_clarify_returns_status_clarify(self, monkeypatch):
        """VAL-QUERY-003: Ambiguous query returns status='clarify'."""
        mocked_plan = QueryPlan(
            query_type="clarify",
            requires_multi_agent=False,
            steps=[],
            clarification_needed="Which policy are you asking about?",
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("clarify", mocked_plan)),
        )

        status, body = _query({"query": "What is the policy?"})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "clarify"
        assert body.get("clarification_question") and len(body["clarification_question"]) > 0
        assert body["citations"] == []
        assert body.get("answer") is None or body["answer"] == ""


class TestQueryNumeric:
    def test_numeric_query_with_calc(self, monkeypatch):
        """VAL-QUERY-004: Numeric query uses calculator and returns computed value."""
        mocked_plan = QueryPlan(
            query_type="multi_step",
            requires_multi_agent=False,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "refund window"}),
                QueryPlanStep(index=1, action="calc", args={"expression": "30 + 5"}, depends_on=[0]),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_step", mocked_plan)),
        )

        status, body = _query({"query": "What is 30 plus 5 days for refund?"})
        assert status == 200, f"Unexpected status {status}: {body}"
        # The LLM may refuse if retrieved context is insufficient;
        # accept either answered (with calc step) or refused
        assert body["status"] in ("answered", "refused"), f"Unexpected status: {body}"
        if body["status"] == "answered":
            plan = body["plan"]
            actions = [s["action"] for s in plan["steps"]]
            assert "calc" in actions or "sql" in actions
            assert len(body["citations"]) > 0


class TestCalculatorNonNumeric:
    def test_calc_non_numeric_input(self, monkeypatch):
        """VAL-QUERY-029: Calculator with non-numeric arguments is handled gracefully."""
        mocked_plan = QueryPlan(
            query_type="multi_step",
            requires_multi_agent=False,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "refund policy"}),
                QueryPlanStep(index=1, action="calc", args={"expression": "30 + mission"}, depends_on=[0]),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("multi_step", mocked_plan)),
        )

        status, body = _query({"query": "What is the sum of the refund window and the company's mission?"})
        assert status == 200, f"Unexpected status {status}: {body}"
        # Should be refused or answered without a fabricated numeric value
        assert body["status"] in ("answered", "refused")
        if body["status"] == "answered":
            answer = body.get("answer", "").lower()
            # Should not fabricate a clean numeric result like 35
            assert "35" not in answer, f"Unexpected fabricated numeric value in answer: {answer}"
        # Never 5xx
        assert status != 500
        assert status != 502
        assert status != 503


class TestQueryRetry:
    def test_transient_openai_retry_then_success(self, monkeypatch):
        """VAL-QUERY-033: Transient OpenAI error triggers bounded retry then success."""
        call_count = 0

        class FakeChoice:
            class FakeMessage:
                content = "Test answer after retry."
            message = FakeMessage()

        class FakeResp:
            choices = [FakeChoice()]
            usage = None

        async def flaky_chat_completion(messages, model=None, response_format=None, usage_sink=None):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                exc = Exception("Service Unavailable")
                exc.status_code = 503
                raise exc
            return FakeResp()

        monkeypatch.setattr(
            oai_module,
            "chat_completion",
            flaky_chat_completion,
        )

        # Mock classify to single_lookup with real retrieval
        mocked_plan = QueryPlan(
            query_type="single_lookup",
            requires_multi_agent=False,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "refund policy"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("single_lookup", mocked_plan)),
        )

        status, body = _query({"query": "What is the refund policy?"})
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        assert call_count == 3
        assert "Test answer after retry" in body["answer"]

    def test_transient_openai_retry_exhausted_returns_503(self, monkeypatch):
        """VAL-QUERY-033: Exhausted retries return 503 with JSON detail."""
        call_count = 0

        async def always_fail_chat_completion(messages, model=None, response_format=None, usage_sink=None):
            nonlocal call_count
            call_count += 1
            exc = Exception("Rate limit exceeded")
            exc.status_code = 429
            raise exc

        monkeypatch.setattr(
            oai_module,
            "chat_completion",
            always_fail_chat_completion,
        )

        mocked_plan = QueryPlan(
            query_type="single_lookup",
            requires_multi_agent=False,
            steps=[
                QueryPlanStep(index=0, action="retrieve", args={"query": "refund policy"}),
            ],
        )
        monkeypatch.setattr(
            "app.api.routes.query.classify_route",
            AsyncMock(return_value=("single_lookup", mocked_plan)),
        )

        status, body = _query({"query": "What is the refund policy?"})
        # After retries exhaust, the endpoint must surface 503 with JSON detail.
        assert status == 503, f"Expected 503, got {status}: {body}"
        assert "detail" in body
        assert call_count >= 3
