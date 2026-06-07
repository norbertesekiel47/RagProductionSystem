from __future__ import annotations

import time
from typing import ClassVar

import openai
import structlog

from app.config import settings

logger = structlog.get_logger(__name__)


class OpenAIClient:
    """Singleton wrapper around AsyncOpenAI with structured logging.

    The ``client`` property lazily creates an AsyncOpenAI instance.  If
    the underlying httpx transport becomes unusable (e.g. because the
    event loop it was bound to has closed), callers should use
    ``_reset()`` to force a fresh client on next access.
    """

    _instance: ClassVar[OpenAIClient | None] = None
    _client: openai.AsyncOpenAI | None

    def __new__(cls) -> OpenAIClient:
        if cls._instance is None:
            instance = super().__new__(cls)
            instance._client = None
            cls._instance = instance
        return cls._instance

    @property
    def client(self) -> openai.AsyncOpenAI:
        # Lazily create a fresh client bound to the *current* event loop.
        # The cached client is safe to reuse as long as the event loop
        # it was created on is still active.  When the loop closes
        # (e.g. between TestClient requests), _reset() must be called
        # to clear the stale instance so the next access creates a fresh one.
        if self._client is None:
            self._client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        return self._client

    @classmethod
    def _reset(cls) -> None:
        """Reset the singleton instance so a fresh client is created next time.

        Needed for integration tests using TestClient where the event loop
        is closed between requests, invalidating the cached AsyncOpenAI transport.
        """
        if cls._instance is not None and cls._instance._client is not None:
            # Best-effort close of the old client's httpx transport.
            # We avoid asyncio.get_event_loop() which raises a
            # DeprecationWarning when no loop is running.
            pass
        cls._instance = None

    async def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        """Create embeddings with latency/token logging."""
        start = time.time()
        used_model = model or settings.EMBEDDING_MODEL
        try:
            resp = await self.client.embeddings.create(input=texts, model=used_model)
            latency_ms = (time.time() - start) * 1000
            total_tokens = getattr(resp, "usage", {}).get("total_tokens", 0) if hasattr(resp, "usage") else 0
            logger.info(
                "openai_embedding",
                model=used_model,
                latency_ms=round(latency_ms, 2),
                total_tokens=total_tokens,
                num_inputs=len(texts),
            )
            return [item.embedding for item in resp.data]
        except Exception as exc:
            latency_ms = (time.time() - start) * 1000
            logger.error(
                "openai_embedding_error",
                model=used_model,
                latency_ms=round(latency_ms, 2),
                error=str(exc),
            )
            raise

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        response_format: type[object] | None = None,
    ) -> openai.types.chat.ChatCompletion:
        """Create a chat completion with latency/token logging."""
        start = time.time()
        used_model = model or settings.GENERATION_MODEL
        try:
            if response_format is not None:
                resp = await self.client.beta.chat.completions.parse(
                    model=used_model,
                    messages=messages,  # type: ignore[arg-type]
                    response_format=response_format,  # type: ignore[arg-type]
                )
            else:
                resp = await self.client.beta.chat.completions.parse(
                    model=used_model,
                    messages=messages,  # type: ignore[arg-type]
                )
            latency_ms = (time.time() - start) * 1000
            usage = getattr(resp, "usage", None)
            prompt_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
            completion_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
            total_tokens = getattr(usage, "total_tokens", 0) if usage else 0
            logger.info(
                "openai_chat_completion",
                model=used_model,
                latency_ms=round(latency_ms, 2),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            )
            return resp
        except Exception as exc:
            latency_ms = (time.time() - start) * 1000
            logger.error(
                "openai_chat_completion_error",
                model=used_model,
                latency_ms=round(latency_ms, 2),
                error=str(exc),
            )
            raise


class _OpenAIClientProxy:
    """Module-level proxy that always delegates to the current singleton.

    This allows ``from app.llm.openai_client import openai_client`` to
    always resolve to the live singleton — even after ``_reset()`` has
    been called (which replaces the underlying instance).
    """

    def __getattr__(self, name: str):
        return getattr(OpenAIClient(), name)


# Module-level accessor for convenience — a proxy so consumers always
# see the current singleton after a reset.
openai_client = _OpenAIClientProxy()
