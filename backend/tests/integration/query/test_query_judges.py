from __future__ import annotations

from unittest.mock import AsyncMock

from app.evaluation.judges import JudgeOutput
from app.main import app
from app.reasoning.planner import QueryPlan, QueryPlanStep
from fastapi.testclient import TestClient

client = TestClient(app)


def _make_gen_resp(content: str) -> object:
    """Fake OpenAI response for answer generation."""

    class FakeMessage:
        pass

    FakeMessage.content = content

    class FakeChoice:
        message = FakeMessage()

    class FakeResp:
        choices = [FakeChoice()]
        usage = None

    return FakeResp()


def _make_judge_resp(score: float, verdict: str, rationale: str) -> object:
    """Fake OpenAI parse response for a judge."""
    parsed = JudgeOutput(score=score, verdict=verdict, rationale=rationale)

    class FakeMessage:
        pass

    FakeMessage.parsed = parsed

    class FakeChoice:
        message = FakeMessage()

    class FakeResp:
        choices = [FakeChoice()]
        usage = None

    return FakeResp()


def _query(payload: dict, force_judge: bool = False) -> tuple[int, dict]:
    url = "/query"
    if force_judge:
        url += "?force_judge=true"
    resp = client.post(url, json=payload)
    return resp.status_code, resp.json()


class TestQueryInlineJudges:
    def test_force_judge_returns_inline_evaluation(self, monkeypatch):
        """POST /query?force_judge=true returns inline evaluation with all 5 judges."""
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

        call_count = 0

        async def fake_chat_completion(messages, model=None, response_format=None, usage_sink=None):
            nonlocal call_count
            call_count += 1
            if response_format is JudgeOutput:
                return _make_judge_resp(0.88, "pass", "Looks good.")
            return _make_gen_resp("The refund window is 30 days.")

        monkeypatch.setattr(
            "app.api.routes.query.openai_client.chat_completion",
            fake_chat_completion,
        )

        status, body = _query({"query": "What is the refund policy?"}, force_judge=True)
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        assert "evaluation" in body
        eval_inline = body["evaluation"]
        assert eval_inline is not None
        judges = eval_inline["judges"]
        assert len(judges) == 5
        expected_names = {"faithfulness", "relevance", "completeness", "conciseness", "tone"}
        actual_names = {j["judge_name"] for j in judges}
        assert actual_names == expected_names

        for j in judges:
            assert "judge_name" in j
            assert "score" in j
            assert "verdict" in j
            assert "rationale" in j
            assert 0.0 <= j["score"] <= 1.0
            assert j["verdict"] in {"pass", "warn", "fail"}
            assert isinstance(j["rationale"], str) and len(j["rationale"]) > 0

        # 1 generation call + 5 judge calls
        assert call_count >= 6

    def test_persisted_evaluations_match_inline(self, monkeypatch):
        """GET /metrics/queries/{id}/evaluations returns persisted evaluations matching inline ones."""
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

        async def fake_chat_completion(messages, model=None, response_format=None, usage_sink=None):
            if response_format is JudgeOutput:
                return _make_judge_resp(0.92, "pass", "Well supported.")
            return _make_gen_resp("You can return items within 30 days.")

        monkeypatch.setattr(
            "app.api.routes.query.openai_client.chat_completion",
            fake_chat_completion,
        )

        status, body = _query({"query": "What is the refund policy?"}, force_judge=True)
        assert status == 200, f"Unexpected status {status}: {body}"
        query_log_id = body["query_log_id"]

        # Fetch persisted evaluations
        resp = client.get(f"/metrics/queries/{query_log_id}/evaluations")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        persisted = resp.json()

        inline_judges = body["evaluation"]["judges"]
        assert len(persisted) == len(inline_judges)

        inline_by_name = {j["judge_name"]: j for j in inline_judges}
        for p in persisted:
            name = p["judge_name"]
            assert name in inline_by_name
            inline = inline_by_name[name]
            assert p["score"] == inline["score"]
            assert p["verdict"] == inline["verdict"]
            assert p["rationale"] == inline["rationale"]
            assert "id" in p
            assert "created_at" in p


class TestQueryJudgeEndpointShape:
    def test_force_judge_false_no_inline_eval(self, monkeypatch):
        """POST /query without force_judge should not include inline evaluation."""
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

        monkeypatch.setattr(
            "app.api.routes.query.openai_client.chat_completion",
            AsyncMock(return_value=_make_gen_resp("30 days.")),
        )

        status, body = _query({"query": "What is the refund policy?"}, force_judge=False)
        assert status == 200, f"Unexpected status {status}: {body}"
        assert body["status"] == "answered"
        assert "evaluation" in body
        # When force_judge=false, evaluation should be None
        assert body["evaluation"] is None
