from __future__ import annotations

import pytest
from app.ingestion.metadata.keywords import extract_keywords


class FakeParsed:
    def __init__(self, keywords: list[str]):
        self.keywords = keywords


class FakeMessage:
    def __init__(self, keywords: list[str]):
        self.parsed = FakeParsed(keywords)


class FakeChoice:
    def __init__(self, keywords: list[str]):
        self.message = FakeMessage(keywords)


class FakeResponse:
    def __init__(self, keywords: list[str]):
        self.choices = [FakeChoice(keywords)]


@pytest.mark.asyncio
async def test_keywords_retries_when_too_few():
    """If the first LLM call returns <5 keywords, a second attempt is made."""
    call_count = 0

    async def fake_parse(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return FakeResponse(["refund", "policy", "eligibility"])
        return FakeResponse(["refund", "policy", "eligibility", "process", "exceptions", "timeline"])

    import app.ingestion.metadata.keywords as keywords_mod
    original = keywords_mod.openai.AsyncOpenAI

    class FakeClient:
        class beta:  # noqa: N801
            class chat:  # noqa: N801
                class completions:  # noqa: N801
                    @staticmethod
                    async def parse(*args, **kwargs):
                        return await fake_parse(*args, **kwargs)

        def __init__(self, **kw):
            pass

    keywords_mod.openai.AsyncOpenAI = FakeClient
    try:
        result = await extract_keywords("some text")
        assert call_count == 2
        assert len(result) >= 5
        assert len(result) <= 10
    finally:
        keywords_mod.openai.AsyncOpenAI = original


@pytest.mark.asyncio
async def test_keywords_single_call_when_valid():
    """If the first LLM call already returns >=5 keywords, no retry happens."""
    call_count = 0

    async def fake_parse(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return FakeResponse(["refund", "policy", "eligibility", "process", "exceptions", "timeline"])

    import app.ingestion.metadata.keywords as keywords_mod
    original = keywords_mod.openai.AsyncOpenAI

    class FakeClient:
        class beta:  # noqa: N801
            class chat:  # noqa: N801
                class completions:  # noqa: N801
                    @staticmethod
                    async def parse(*args, **kwargs):
                        return await fake_parse(*args, **kwargs)

        def __init__(self, **kw):
            pass

    keywords_mod.openai.AsyncOpenAI = FakeClient
    try:
        result = await extract_keywords("some text")
        assert call_count == 1
        assert len(result) >= 5
        assert len(result) <= 10
    finally:
        keywords_mod.openai.AsyncOpenAI = original
