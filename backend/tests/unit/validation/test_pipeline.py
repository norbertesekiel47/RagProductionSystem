from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from app.api.schemas import ValidationSubResult
from app.validation.pipeline import ValidationOutcome, run_validation_pipeline


@pytest.fixture
def sample_chunks() -> list[dict]:
    return [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_filename": "doc.md",
            "section_heading": "Sec1",
            "text": "Real info",
            "version": 1,
            "access_level": "all_employees",
        },
        {
            "chunk_id": "c2",
            "document_id": "d2",
            "document_filename": "doc2.md",
            "section_heading": "Sec2",
            "text": "More info",
            "version": 2,
            "access_level": "all_employees",
        },
    ]


class TestValidationPipeline:
    async def test_all_pass_no_regeneration(self, monkeypatch, sample_chunks):
        """When all validators pass on first pass, answer is accepted with regeneration_count=0."""
        monkeypatch.setattr(
            "app.validation.pipeline.gatekeeper_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )

        result = await run_validation_pipeline(
            query="What is the policy?",
            answer="The policy is 30 days.",
            chunks=sample_chunks,
        )

        assert isinstance(result, ValidationOutcome)
        assert result.status == "accepted"
        assert result.answer == "The policy is 30 days."
        assert result.validation.regeneration_count == 0
        assert result.validation.failed_node is None
        assert result.validation.gatekeeper.verdict == "pass"
        assert result.validation.auditor.verdict == "pass"
        assert result.validation.strategist.verdict == "pass"
        assert result.validation.auditor.score == 0.95

    async def test_gatekeeper_fail_then_pass_after_regeneration(self, monkeypatch, sample_chunks):
        """Gatekeeper fails first pass, regeneration fixes it, second pass passes."""
        call_count = 0

        async def gk(query, answer, chunks, usage_sink=None):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return ValidationSubResult(score=0.2, verdict="fail", rationale="Drift detected")
            return ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")

        monkeypatch.setattr("app.validation.pipeline.gatekeeper_check", gk)
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )

        regenerated_answer = "Fixed answer."
        monkeypatch.setattr(
            "app.validation.pipeline._regenerate_answer",
            AsyncMock(return_value=regenerated_answer),
        )

        result = await run_validation_pipeline(
            query="What is the policy?",
            answer="Off-topic answer.",
            chunks=sample_chunks,
        )

        assert result.status == "accepted"
        assert result.answer == regenerated_answer
        assert result.validation.regeneration_count == 1
        assert result.validation.failed_node is None
        assert result.validation.gatekeeper.verdict == "pass"

    async def test_auditor_fail_then_still_fail_after_regeneration(self, monkeypatch, sample_chunks):
        """Auditor fails both passes; result is refused with failed_node='auditor'."""
        monkeypatch.setattr(
            "app.validation.pipeline.gatekeeper_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.1, verdict="fail", rationale="Hallucination")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline._regenerate_answer",
            AsyncMock(return_value="Regenerated answer."),
        )

        result = await run_validation_pipeline(
            query="What is the policy?",
            answer="Hallucinated answer.",
            chunks=sample_chunks,
        )

        assert result.status == "refused"
        assert result.validation.regeneration_count == 1
        assert result.validation.failed_node == "auditor"
        assert result.validation.auditor.verdict == "fail"
        assert result.validation.gatekeeper.verdict == "pass"
        assert "I cannot answer this from the available documents." in result.answer

    async def test_strategist_warn_does_not_trigger_regeneration(self, monkeypatch, sample_chunks):
        """Strategist 'warn' should not trigger regeneration; answer is accepted."""
        monkeypatch.setattr(
            "app.validation.pipeline.gatekeeper_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.5, verdict="warn", rationale="Missing caveat")),
        )

        result = await run_validation_pipeline(
            query="What is the policy?",
            answer="The policy is 30 days.",
            chunks=sample_chunks,
        )

        assert result.status == "accepted"
        assert result.validation.regeneration_count == 0
        assert result.validation.strategist.verdict == "warn"
        assert result.validation.failed_node is None

    async def test_gatekeeper_excludes_off_topic_chunks(self, monkeypatch, sample_chunks):
        """Gatekeeper failure with excluded chunk IDs removes them from chunks list for regeneration."""
        call_count = [0]

        async def gk(query, answer, chunks, usage_sink=None):
            call_count[0] += 1
            if call_count[0] == 1:
                return ValidationSubResult(
                    score=0.2,
                    verdict="fail",
                    rationale="Chunk c2 is off-topic",
                    excluded_chunk_ids=["c2"],
                )
            return ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")

        monkeypatch.setattr("app.validation.pipeline.gatekeeper_check", gk)
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )

        regenerate_mock = AsyncMock(return_value="Fixed answer.")
        monkeypatch.setattr("app.validation.pipeline._regenerate_answer", regenerate_mock)

        result = await run_validation_pipeline(
            query="What is the policy?",
            answer="Off-topic answer.",
            chunks=sample_chunks,
        )

        assert result.status == "accepted"
        # Regenerate should have been called with filtered chunks (only c1)
        args, kwargs = regenerate_mock.call_args
        # _regenerate_answer is called positionally: (query, answer, chunks, feedback, failed_node)
        filtered_chunks = args[2]
        assert len(filtered_chunks) == 1
        assert filtered_chunks[0]["chunk_id"] == "c1"

    async def test_freshness_caveat_appended_on_strategist_warn(self, monkeypatch, sample_chunks):
        """When strategist returns a freshness caveat, it is appended to the accepted answer."""
        monkeypatch.setattr(
            "app.validation.pipeline.gatekeeper_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(
                return_value=ValidationSubResult(
                    score=0.6,
                    verdict="warn",
                    rationale="Uses older version",
                    freshness_caveat="This information may be outdated.",
                )
            ),
        )

        result = await run_validation_pipeline(
            query="What is the policy?",
            answer="The policy is 30 days.",
            chunks=sample_chunks,
        )

        assert result.status == "accepted"
        assert "This information may be outdated." in result.answer

    async def test_no_third_pass(self, monkeypatch, sample_chunks):
        """Validators are called at most twice (first pass + second pass); no third unconditional pass."""
        gk_calls = [0]
        au_calls = [0]
        st_calls = [0]

        async def gk(query, answer, chunks, usage_sink=None):
            gk_calls[0] += 1
            if gk_calls[0] == 1:
                return ValidationSubResult(score=0.2, verdict="fail", rationale="Drift")
            return ValidationSubResult(score=0.9, verdict="pass", rationale="OK")

        async def au(answer, chunks, usage_sink=None):
            au_calls[0] += 1
            return ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")

        async def st(query, answer, chunks, usage_sink=None):
            st_calls[0] += 1
            return ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")

        monkeypatch.setattr("app.validation.pipeline.gatekeeper_check", gk)
        monkeypatch.setattr("app.validation.pipeline.auditor_check", au)
        monkeypatch.setattr("app.validation.pipeline.strategist_check", st)
        monkeypatch.setattr(
            "app.validation.pipeline._regenerate_answer",
            AsyncMock(return_value="Fixed."),
        )

        result = await run_validation_pipeline(
            query="Q",
            answer="Bad.",
            chunks=sample_chunks,
        )

        assert result.status == "accepted"
        # gatekeeper called twice (first + second pass); auditor/strategist only
        # called in the second pass because gatekeeper failed the first pass.
        assert gk_calls[0] == 2
        assert au_calls[0] == 1
        assert st_calls[0] == 1

    async def test_auditor_fail_then_refusal_preserved_after_regeneration(self, monkeypatch, sample_chunks):
        """Auditor fails first pass, regeneration produces a canonical refusal,
        second pass passes — the final result must preserve the first-pass
        auditor failure so the response shows what triggered regeneration."""
        monkeypatch.setattr(
            "app.validation.pipeline.gatekeeper_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline._regenerate_answer",
            AsyncMock(return_value="I cannot answer this from the available documents."),
        )

        # Patch first-pass auditor to fail, overriding the default mock
        async def au1(answer, chunks, usage_sink=None):
            # Only fail on first call (first pass); second call (second pass) passes
            au1.call_count = getattr(au1, "call_count", 0) + 1
            if au1.call_count == 1:
                return ValidationSubResult(score=0.1, verdict="fail", rationale="Unsupported claims")
            return ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")

        monkeypatch.setattr("app.validation.pipeline.auditor_check", au1)

        result = await run_validation_pipeline(
            query="Q",
            answer="Bad.",
            chunks=sample_chunks,
        )

        assert result.status == "refused"
        assert result.answer == "I cannot answer this from the available documents."
        assert result.validation.regeneration_count == 1
        assert result.validation.failed_node == "auditor"
        assert result.validation.auditor.verdict == "fail"
        assert result.validation.auditor.rationale == "Unsupported claims"

    async def test_gatekeeper_fail_then_refusal_preserved_after_regeneration(self, monkeypatch, sample_chunks):
        """Gatekeeper fails first pass, regeneration produces a canonical refusal,
        second pass passes — the final result must preserve the first-pass
        gatekeeper failure."""
        async def gk(query, answer, chunks, usage_sink=None):
            gk.call_count = getattr(gk, "call_count", 0) + 1
            if gk.call_count == 1:
                return ValidationSubResult(score=0.2, verdict="fail", rationale="Off-topic")
            return ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")

        monkeypatch.setattr("app.validation.pipeline.gatekeeper_check", gk)
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.95, verdict="pass", rationale="Grounded")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline._regenerate_answer",
            AsyncMock(return_value="I cannot answer this from the available documents."),
        )

        result = await run_validation_pipeline(
            query="Q",
            answer="Bad.",
            chunks=sample_chunks,
        )

        assert result.status == "refused"
        assert result.answer == "I cannot answer this from the available documents."
        assert result.validation.regeneration_count == 1
        assert result.validation.failed_node == "gatekeeper"
        assert result.validation.gatekeeper.verdict == "fail"
        assert result.validation.gatekeeper.rationale == "Off-topic"

    async def test_canonical_refusal_no_appended_rationale(self, monkeypatch, sample_chunks):
        """A refused answer contains exactly the canonical refusal text."""
        monkeypatch.setattr(
            "app.validation.pipeline.gatekeeper_check",
            AsyncMock(return_value=ValidationSubResult(score=0.9, verdict="pass", rationale="On topic")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.auditor_check",
            AsyncMock(return_value=ValidationSubResult(score=0.1, verdict="fail", rationale="Hallucination")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline.strategist_check",
            AsyncMock(return_value=ValidationSubResult(score=0.8, verdict="pass", rationale="Complete")),
        )
        monkeypatch.setattr(
            "app.validation.pipeline._regenerate_answer",
            AsyncMock(return_value="Regenerated."),
        )

        result = await run_validation_pipeline(
            query="Q",
            answer="Bad.",
            chunks=sample_chunks,
        )

        assert result.status == "refused"
        assert result.answer == "I cannot answer this from the available documents."
        assert "Hallucination" not in result.answer
