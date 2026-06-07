from __future__ import annotations

import pytest
from app.ingestion.metadata.summary import generate_summary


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

    async def fake_parse(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return FakeResponse("Short summary.")
        return FakeResponse(
            "This is a much longer summary that contains multiple sentences and many words. "
            "It clearly describes the content in detail for the reader. "
            "The summary is now at least three sentences long and exceeds thirty words."
        )

    import app.ingestion.metadata.summary as summary_mod
    original = summary_mod.openai.AsyncOpenAI

    class FakeClient:
        class beta:  # noqa: N801
            class chat:  # noqa: N801
                class completions:  # noqa: N801
                    @staticmethod
                    async def parse(*args, **kwargs):
                        return await fake_parse(*args, **kwargs)

        def __init__(self, **kw):
            pass

    summary_mod.openai.AsyncOpenAI = FakeClient
    try:
        result = await generate_summary("some text")
        assert call_count == 2
        sentences = [s for s in result.replace("!", ".").replace("?", ".").split(".") if s.strip()]
        assert len(sentences) >= 2
        assert len(result.split()) >= 30
    finally:
        summary_mod.openai.AsyncOpenAI = original


@pytest.mark.asyncio
async def test_summary_single_call_when_valid():
    """If the first LLM call already returns a valid summary, no retry happens."""
    call_count = 0

    async def fake_parse(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return FakeResponse(
            "This is a valid summary with multiple sentences that meets all requirements. "
            "It describes the content clearly and thoroughly for the reader. "
            "There are at least three sentences here and more than thirty words total."
        )

    import app.ingestion.metadata.summary as summary_mod
    original = summary_mod.openai.AsyncOpenAI

    class FakeClient:
        class beta:  # noqa: N801
            class chat:  # noqa: N801
                class completions:  # noqa: N801
                    @staticmethod
                    async def parse(*args, **kwargs):
                        return await fake_parse(*args, **kwargs)

        def __init__(self, **kw):
            pass

    summary_mod.openai.AsyncOpenAI = FakeClient
    try:
        result = await generate_summary("some text")
        assert call_count == 1
        sentences = [s for s in result.replace("!", ".").replace("?", ".").split(".") if s.strip()]
        assert len(sentences) >= 2
        assert len(result.split()) >= 30
    finally:
        summary_mod.openai.AsyncOpenAI = original
