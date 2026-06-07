from __future__ import annotations

import pytest
from app.ingestion.metadata.summary import generate_summary
from app.llm.openai_client import openai_client


class FakeParsed:
    def __init__(self, summary: str):
        self.summary = summary


class FakeMessage:
    def __init__(self, summary: str):
        self.parsed = FakeParsed(summary)


class FakeChoice:
    def __init__(self, summary: str):
        self.message = FakeMessage(summary)


class FakeResponse:
    def __init__(self, summary: str):
        self.choices = [FakeChoice(summary)]


@pytest.mark.asyncio
async def test_summary_retries_when_too_short():
    """If the first LLM call returns a 1-sentence summary, a second attempt is made."""
    call_count = 0

    async def fake_chat_completion(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return FakeResponse("Short summary.")
        return FakeResponse(
            "This is a much longer summary that contains multiple sentences and many words. "
            "It clearly describes the content in detail for the reader. "
            "The summary is now at least three sentences long and exceeds thirty words."
        )

    original = openai_client.chat_completion
    openai_client.chat_completion = fake_chat_completion  # type: ignore[method-assign]
    try:
        result = await generate_summary("some text")
        assert call_count == 2
        sentences = [s for s in result.replace("!", ".").replace("?", ".").split(".") if s.strip()]
        assert len(sentences) >= 2
        assert len(result.split()) >= 30
    finally:
        openai_client.chat_completion = original  # type: ignore[method-assign]


@pytest.mark.asyncio
async def test_summary_single_call_when_valid():
    """If the first LLM call already returns a valid summary, no retry happens."""
    call_count = 0

    async def fake_chat_completion(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return FakeResponse(
            "This is a valid summary with multiple sentences that meets all requirements. "
            "It describes the content clearly and thoroughly for the reader. "
            "There are at least three sentences here and more than thirty words total."
        )

    original = openai_client.chat_completion
    openai_client.chat_completion = fake_chat_completion  # type: ignore[method-assign]
    try:
        result = await generate_summary("some text")
        assert call_count == 1
        sentences = [s for s in result.replace("!", ".").replace("?", ".").split(".") if s.strip()]
        assert len(sentences) >= 2
        assert len(result.split()) >= 30
    finally:
        openai_client.chat_completion = original  # type: ignore[method-assign]
