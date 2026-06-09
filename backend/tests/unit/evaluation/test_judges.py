from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from app.evaluation.judges import (
    JudgeOutput,
    completeness_judge,
    conciseness_judge,
    faithfulness_judge,
    relevance_judge,
    run_judges,
    tone_judge,
)


def _make_fake_resp(score: float, verdict: str, rationale: str) -> object:
    """Build a fake OpenAI parse response with the given judge output."""
    parsed = JudgeOutput(score=score, verdict=verdict, rationale=rationale)

    class FakeMessage:
        pass

    FakeMessage.parsed = parsed

    class FakeChoice:
        message = FakeMessage()

    class FakeResp:
        choices = [FakeChoice()]

    return FakeResp()


@pytest.fixture
def sample_chunks() -> list[dict]:
    return [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_filename": "doc.md",
            "section_heading": "Policy",
            "text": "The refund window is 30 days.",
            "version": 1,
            "access_level": "all_employees",
        },
    ]


class TestRunJudges:
    async def test_all_five_judges_return_correct_structure(self, monkeypatch, sample_chunks):
        """run_judges with all 5 judges returns list of 5 dicts with expected keys."""
        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            AsyncMock(
                return_value=_make_fake_resp(0.85, "pass", "Looks good.")
            ),
        )

        results = await run_judges(
            query="What is the refund policy?",
            answer="30 days.",
            chunks=sample_chunks,
        )

        assert isinstance(results, list)
        assert len(results) == 5
        expected_names = {"faithfulness", "relevance", "completeness", "conciseness", "tone"}
        actual_names = {r["judge_name"] for r in results}
        assert actual_names == expected_names

        for r in results:
            assert "judge_name" in r
            assert "score" in r
            assert "verdict" in r
            assert "rationale" in r
            assert 0.0 <= r["score"] <= 1.0
            assert r["verdict"] in {"pass", "warn", "fail"}
            assert isinstance(r["rationale"], str) and len(r["rationale"]) > 0


class TestIndividualJudges:
    async def test_faithfulness_judge(self, monkeypatch, sample_chunks):
        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            AsyncMock(return_value=_make_fake_resp(0.92, "pass", "Fully supported.")),
        )
        result = await faithfulness_judge(
            query="Refund policy?", answer="30 days.", chunks=sample_chunks
        )
        assert 0.0 <= result["score"] <= 1.0
        assert result["verdict"] in {"pass", "warn", "fail"}
        assert result["rationale"]
        assert result["judge_name"] == "faithfulness"

    async def test_relevance_judge(self, monkeypatch):
        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            AsyncMock(return_value=_make_fake_resp(0.75, "warn", "Slightly off-topic.")),
        )
        result = await relevance_judge(query="Refund policy?", answer="30 days.")
        assert 0.0 <= result["score"] <= 1.0
        assert result["verdict"] in {"pass", "warn", "fail"}
        assert result["rationale"]
        assert result["judge_name"] == "relevance"

    async def test_completeness_judge(self, monkeypatch):
        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            AsyncMock(return_value=_make_fake_resp(0.6, "warn", "Missing details.")),
        )
        result = await completeness_judge(query="Refund policy?", answer="30 days.")
        assert 0.0 <= result["score"] <= 1.0
        assert result["verdict"] in {"pass", "warn", "fail"}
        assert result["rationale"]
        assert result["judge_name"] == "completeness"

    async def test_conciseness_judge(self, monkeypatch):
        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            AsyncMock(return_value=_make_fake_resp(0.95, "pass", "Crisp and focused.")),
        )
        result = await conciseness_judge(query="Refund policy?", answer="30 days.")
        assert 0.0 <= result["score"] <= 1.0
        assert result["verdict"] in {"pass", "warn", "fail"}
        assert result["rationale"]
        assert result["judge_name"] == "conciseness"

    async def test_tone_judge(self, monkeypatch):
        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            AsyncMock(return_value=_make_fake_resp(0.88, "pass", "Professional tone.")),
        )
        result = await tone_judge(query="Refund policy?", answer="30 days.")
        assert 0.0 <= result["score"] <= 1.0
        assert result["verdict"] in {"pass", "warn", "fail"}
        assert result["rationale"]
        assert result["judge_name"] == "tone"


class TestJudgeErrorFallback:
    async def test_judge_returns_fail_on_exception(self, monkeypatch):
        """When openai_client.chat_completion raises, judge returns score=0, verdict=fail."""

        async def boom(*args, **kwargs):
            raise RuntimeError("API down")

        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            boom,
        )

        result = await relevance_judge(query="Q", answer="A")
        assert result["score"] == 0.0
        assert result["verdict"] == "fail"
        assert "API down" in result["rationale"]
        assert result["judge_name"] == "relevance"

    async def test_run_judges_partial_failure(self, monkeypatch, sample_chunks):
        """One judge failing should not break the others."""
        call_count = 0

        async def flaky_chat(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 3:
                raise RuntimeError("Boom")
            return _make_fake_resp(0.8, "pass", "OK")

        monkeypatch.setattr(
            "app.evaluation.judges.openai_client.chat_completion",
            flaky_chat,
        )

        results = await run_judges(query="Q", answer="A", chunks=sample_chunks)
        assert len(results) == 5
        # Third judge should have failed but the rest succeeded
        assert results[2]["score"] == 0.0
        assert results[2]["verdict"] == "fail"
        assert results[0]["score"] == 0.8
        assert results[4]["score"] == 0.8
