from __future__ import annotations

import time
from typing import Any

import openai
import structlog

from app.config import settings

logger = structlog.get_logger(__name__)


def _extract_chat_usage(resp: openai.types.chat.ChatCompletion) -> dict[str, int]:
    usage = getattr(resp, "usage", None)
    return {
        "prompt_tokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
        "completion_tokens": getattr(usage, "completion_tokens", 0) if usage else 0,
        "total_tokens": getattr(usage, "total_tokens", 0) if usage else 0,
    }


class OpenAIClient:
    """Singleton wrapper around AsyncOpenAI with structured logging."""

    _instance: OpenAIClient | None = None
    _client: openai.AsyncOpenAI

    def __new__(cls) -> OpenAIClient:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        return cls._instance

    @property
    def client(self) -> openai.AsyncOpenAI:
        return self._client

    @classmethod
    def _reset(cls) -> None:
        """Reset the singleton instance so a fresh client is created next time.

        Needed for integration tests using TestClient where the event loop
        is closed between requests, invalidating the cached AsyncOpenAI transport.
        """
        cls._instance = None

    async def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        """Create embeddings with latency/token logging."""
        start = time.time()
        used_model = model or settings.EMBEDDING_MODEL
        try:
            resp = await self._client.embeddings.create(input=texts, model=used_model)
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
        usage_sink: dict[str, Any] | None = None,
    ) -> openai.types.chat.ChatCompletion:
        """Create a chat completion with latency/token logging.

        If *usage_sink* is provided, token counts are accumulated into it under
        keys ``prompt_tokens`` and ``completion_tokens``.
        """
        start = time.time()
        used_model = model or settings.GENERATION_MODEL
        try:
            if response_format is not None:
                resp = await self._client.beta.chat.completions.parse(
                    model=used_model,
                    messages=messages,  # type: ignore[arg-type]
                    response_format=response_format,  # type: ignore[arg-type]
                )
            else:
                resp = await self._client.beta.chat.completions.parse(
                    model=used_model,
                    messages=messages,  # type: ignore[arg-type]
                )
            latency_ms = (time.time() - start) * 1000
            usage = _extract_chat_usage(resp)
            logger.info(
                "openai_chat_completion",
                model=used_model,
                latency_ms=round(latency_ms, 2),
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
                total_tokens=usage["total_tokens"],
            )
            if usage_sink is not None:
                from typing import cast
                usage_sink["input_tokens"] = cast(int, usage_sink.get("input_tokens", 0)) + usage["prompt_tokens"]
                usage_sink["output_tokens"] = cast(int, usage_sink.get("output_tokens", 0)) + usage["completion_tokens"]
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


# Module-level accessor for convenience
openai_client = OpenAIClient()
