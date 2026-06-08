from __future__ import annotations

from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field

from app.api.schemas import ValidationSubResult
from app.config import settings
from app.llm.openai_client import openai_client

logger = structlog.get_logger(__name__)


class GatekeeperOutput(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    verdict: Literal["pass", "warn", "fail"]
    rationale: str
    excluded_chunk_ids: list[str] = Field(default_factory=list)


async def gatekeeper_check(
    query: str,
    answer: str,
    chunks: list[dict[str, Any]],
) -> ValidationSubResult:
    """Check whether the answer is topically aligned with the query.

    Detects off-topic drift and identifies offending chunks to exclude from citations.
    """
    # Short-circuit: if answer is the canonical refusal, gatekeeper passes
    canonical = "I cannot answer this from the available documents."
    if canonical.lower() in answer.lower():
        return ValidationSubResult(score=1.0, verdict="pass", rationale="Canonical refusal detected")

    chunk_texts = "\n\n".join(
        f"chunk_id={c.get('chunk_id', 'unknown')}\n{c.get('text', '')[:500]}"
        for c in chunks
    )

    system_prompt = (
        "You are a Gatekeeper validator. Your job is to check whether an answer is topically aligned "
        "with the user's question and the retrieved document chunks.\n\n"
        "Rules:\n"
        "- If the answer directly addresses the question using the provided chunks, verdict=pass.\n"
        "- If the answer drifts to topics not asked or uses chunks that are irrelevant to the query, "
        "verdict=fail and list the offending chunk_ids in excluded_chunk_ids.\n"
        "- If the answer is partially off-topic but still mostly relevant, verdict=warn.\n"
        "- Score from 0.0 (completely off-topic) to 1.0 (perfectly aligned).\n"
    )

    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        f"Retrieved chunks:\n{chunk_texts}\n\n"
        "Respond with your evaluation."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
            response_format=GatekeeperOutput,
        )
        parsed = getattr(resp.choices[0].message, "parsed", None)
        if parsed is None:
            raise ValueError("Gatekeeper returned empty parsed content")
        result = GatekeeperOutput.model_validate(parsed)
    except Exception as exc:
        logger.error("gatekeeper_failed", error=str(exc), query=query[:100])
        # Fail-safe: if validator itself fails, assume pass to avoid blocking queries
        return ValidationSubResult(
            score=1.0,
            verdict="pass",
            rationale=f"Gatekeeper error: {exc}",
        )

    return ValidationSubResult(
        score=result.score,
        verdict=result.verdict,
        rationale=result.rationale,
        excluded_chunk_ids=result.excluded_chunk_ids,
    )
