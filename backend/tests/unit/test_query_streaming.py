"""Unit tests for /query SSE streaming helpers (no OpenAI)."""

from __future__ import annotations

import json

from app.api.routes.query import _chunk_answer, _stream_query_response
from app.api.schemas import (
    CitationItem,
    Plan,
    QueryResponse,
    ValidationResult,
    ValidationSubResult,
)


def _synthetic_response(answer: str = "The refund window is 60 days for digital goods.") -> QueryResponse:
    sub = ValidationSubResult(score=1.0, verdict="pass", rationale="")
    return QueryResponse(
        status="answered",
        answer=answer,
        citations=[
            CitationItem(
                chunk_id="11111111-1111-1111-1111-111111111111",
                document_id="22222222-2222-2222-2222-222222222222",
                document_filename="refund_policy.md",
                section_heading="Refund Window",
                version=2,
                access_level="all_employees",
            )
        ],
        plan=Plan(query_type="simple", requires_multi_agent=False, steps=[]),
        query_log_id="33333333-3333-3333-3333-333333333333",
        latency_ms=42,
        validation=ValidationResult(gatekeeper=sub, auditor=sub, strategist=sub, regeneration_count=0),
    )


class TestChunkAnswer:
    def test_empty_text_yields_no_chunks(self):
        assert _chunk_answer("") == []

    def test_chunks_concatenate_back_to_original(self):
        text = "The refund window is 60 days for digital goods."
        assert "".join(_chunk_answer(text)) == text

    def test_multiword_answer_produces_at_least_three_chunks(self):
        chunks = _chunk_answer("alpha beta gamma delta")
        assert len(chunks) >= 3


class TestStreamQueryResponse:
    async def test_emits_token_events_then_done(self):
        resp = _synthetic_response()
        raw = b"".join([chunk async for chunk in _stream_query_response(resp)])
        body = raw.decode("utf-8")

        # Parse SSE events
        events = []
        for block in body.split("\n\n"):
            if not block.strip():
                continue
            lines = block.split("\n")
            event = next((line[len("event: "):] for line in lines if line.startswith("event: ")), None)
            data = next((line[len("data: "):] for line in lines if line.startswith("data: ")), None)
            events.append((event, json.loads(data) if data else None))

        token_events = [e for e in events if e[0] == "token"]
        done_events = [e for e in events if e[0] == "done"]

        assert len(token_events) >= 3
        assert len(done_events) == 1

        # Concatenated tokens reproduce the answer.
        streamed_text = "".join(e[1]["text"] for e in token_events)
        assert streamed_text == resp.answer

        # The done event carries the full structured payload.
        done = done_events[0][1]
        assert done["status"] == "answered"
        assert done["query_log_id"] == resp.query_log_id
        assert done["answer"] == resp.answer
        assert len(done["citations"]) == 1
        assert done["citations"][0]["version"] == 2

    async def test_refusal_streams_refusal_reason(self):
        sub = ValidationSubResult(score=0.0, verdict="fail", rationale="")
        refusal = QueryResponse(
            status="refused",
            answer=None,
            refusal_reason="I cannot answer this from the available documents.",
            citations=[],
            plan=Plan(query_type="simple", requires_multi_agent=False, steps=[]),
            query_log_id="44444444-4444-4444-4444-444444444444",
            latency_ms=10,
            validation=ValidationResult(gatekeeper=sub, auditor=sub, strategist=sub, regeneration_count=0),
        )
        raw = b"".join([chunk async for chunk in _stream_query_response(refusal)])
        body = raw.decode("utf-8")
        assert "I cannot answer this from the available documents." in body
        assert "event: done" in body
