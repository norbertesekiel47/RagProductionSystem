from __future__ import annotations

import asyncio
import time

import openai
import structlog

from app.config import settings

logger = structlog.get_logger(__name__)


async def embed_texts(
    texts: list[str],
    usage_sink: dict[str, object] | None = None,
) -> list[list[float]]:
    if not texts:
        return []

    from app.llm.openai_client import openai_client

    model = settings.EMBEDDING_MODEL

    embeddings: list[list[float]] = []
    batch_size = 100  # OpenAI limit

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        attempt = 0
        max_retries = 5
        while True:
            start = time.time()
            try:
                resp = await openai_client.client.embeddings.create(input=batch, model=model)
                latency_ms = (time.time() - start) * 1000
                usage = getattr(resp, "usage", None)
                total_tokens = getattr(usage, "total_tokens", 0) if usage is not None else 0
                logger.info(
                    "openai_embedding",
                    model=model,
                    latency_ms=round(latency_ms, 2),
                    total_tokens=total_tokens,
                    num_inputs=len(batch),
                    batch_index=i // batch_size,
                )
                if usage_sink is not None:
                    from typing import cast
                    usage_sink["input_tokens"] = cast(int, usage_sink.get("input_tokens", 0)) + total_tokens
                    usage_sink["output_tokens"] = cast(int, usage_sink.get("output_tokens", 0)) + 0
                for item in resp.data:
                    embeddings.append(item.embedding)
                break
            except openai.RateLimitError:
                latency_ms = (time.time() - start) * 1000
                attempt += 1
                if attempt > max_retries:
                    logger.error(
                        "openai_embedding_error",
                        model=model,
                        latency_ms=round(latency_ms, 2),
                        error="Rate limit exceeded after retries",
                        attempts=attempt,
                    )
                    raise
                wait = 2**attempt  # exponential backoff
                logger.warning(
                    "openai_rate_limit_retry",
                    model=model,
                    attempt=attempt,
                    wait_seconds=wait,
                    latency_ms=round(latency_ms, 2),
                )
                await asyncio.sleep(wait)
            except openai.APIStatusError as exc:
                latency_ms = (time.time() - start) * 1000
                if exc.status_code in (429, 503):
                    attempt += 1
                    if attempt > max_retries:
                        logger.error(
                            "openai_embedding_error",
                            model=model,
                            latency_ms=round(latency_ms, 2),
                            error=f"API status {exc.status_code} after retries",
                            attempts=attempt,
                        )
                        raise
                    wait = 2**attempt
                    logger.warning(
                        "openai_status_retry",
                        model=model,
                        status_code=exc.status_code,
                        attempt=attempt,
                        wait_seconds=wait,
                        latency_ms=round(latency_ms, 2),
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error(
                        "openai_embedding_error",
                        model=model,
                        latency_ms=round(latency_ms, 2),
                        error=str(exc),
                    )
                    raise
            except openai.APIConnectionError:
                # Transient network/connection failures (includes APITimeoutError).
                latency_ms = (time.time() - start) * 1000
                attempt += 1
                if attempt > max_retries:
                    logger.error(
                        "openai_embedding_error",
                        model=model,
                        latency_ms=round(latency_ms, 2),
                        error="Connection error after retries",
                        attempts=attempt,
                    )
                    raise
                wait = 2**attempt
                logger.warning(
                    "openai_connection_retry",
                    model=model,
                    attempt=attempt,
                    wait_seconds=wait,
                    latency_ms=round(latency_ms, 2),
                )
                await asyncio.sleep(wait)
            except Exception as exc:
                latency_ms = (time.time() - start) * 1000
                logger.error(
                    "openai_embedding_error",
                    model=model,
                    latency_ms=round(latency_ms, 2),
                    error=str(exc),
                )
                raise

    return embeddings
