"""Shared fixtures for integration tests.

The OpenAIClient singleton holds an AsyncOpenAI transport bound to a
specific event loop.  When TestClient closes the loop after a request,
subsequent requests fail with ``openai.APIConnectionError``.  Resetting
the singleton before each test forces a fresh client bound to the new
loop.
"""

import pytest


@pytest.fixture(autouse=True)
def _reset_openai_singleton():
    """Reset OpenAIClient singleton so each test gets a fresh event-loop binding."""
    from app.llm.openai_client import OpenAIClient

    OpenAIClient._reset()
    yield
    OpenAIClient._reset()

