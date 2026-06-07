from __future__ import annotations

import asyncio
import logging

import openai

from app.config import settings

logger = logging.getLogger(__name__)


async def embed_texts(texts: list[str]) -> list[list[float]]:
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
            try:
                resp = await openai_client.client.embeddings.create(input=batch, model=model)
                for item in resp.data:
                    embeddings.append(item.embedding)
                break
            except openai.RateLimitError:
                attempt += 1
                if attempt > max_retries:
                    logger.error("Rate limit exceeded after %d retries", max_retries)
                    raise
                wait = 2**attempt  # exponential backoff
                logger.warning("OpenAI rate limit, retrying in %ds", wait)
                await asyncio.sleep(wait)
            except openai.APIStatusError as exc:
                if exc.status_code in (429, 503):
                    attempt += 1
                    if attempt > max_retries:
                        logger.error("API error after %d retries", max_retries)
                        raise
                    wait = 2**attempt
                    logger.warning("OpenAI %s, retrying in %ds", exc.status_code, wait)
                    await asyncio.sleep(wait)
                else:
                    raise

    return embeddings
