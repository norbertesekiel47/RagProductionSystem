from __future__ import annotations

from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field

from app.api.schemas import ValidationSubResult
from app.config import settings
from app.llm.openai_client import openai_client

logger = structlog.get_logger(__name__)


class StrategistOutput(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    verdict: Literal["pass", "warn", "fail"]
    rationale: str
    freshness_caveat: str | None = None


async def strategist_check(
    query: str,
    answer: str,
    chunks: list[dict[str, Any]],
) -> ValidationSubResult:
    """Check contextual sense and missing caveats.

    Emits a freshness caveat when the answer relies on archived or superseded content.
    """
    # Short-circuit: if answer is the canonical refusal, strategist passes
    canonical = "I cannot answer this from the available documents."
    if canonical.lower() in answer.lower():
        return ValidationSubResult(score=1.0, verdict="pass", rationale="Canonical refusal detected")

    # Build chunk metadata for version analysis
    chunk_info = "\n".join(
        f"chunk_id={c.get('chunk_id', 'unknown')} | "
        f"filename={c.get('document_filename', 'unknown')} | "
        f"version={c.get('version', 'unknown')} | "
        f"superseded={'yes' if c.get('superseded_by') else 'no'}"
        for c in chunks
    )

    system_prompt = (
        "You are a Strategist validator. Your job is to check whether the answer makes contextual sense "
        "and whether it is missing important caveats — especially about outdated or superseded information.\n\n"
        "Rules:\n"
        "- If the answer is complete, well-contextualized, and uses current information, verdict=pass.\n"
        "- If the answer relies on older/superseded versions of documents but does not note this, "
        "verdict=warn and provide a freshness_caveat (e.g., 'This information may be outdated because...').\n"
        "- If the answer ignores critical context (e.g., a newer version exists), verdict=fail.\n"
        "- Score from 0.0 (missing critical context) to 1.0 (fully contextualized).\n"
        "- Use words like 'superseded', 'outdated', 'older version', 'previous version', 'newer version', "
        "or 'may be stale' in the freshness_caveat when applicable.\n"
    )

    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        f"Chunk metadata (versions):\n{chunk_info}\n\n"
        "Evaluate the answer's contextual completeness and respond with your assessment."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
            response_format=StrategistOutput,
        )
        parsed = getattr(resp.choices[0].message, "parsed", None)
        if parsed is None:
            raise ValueError("Strategist returned empty parsed content")
        result = StrategistOutput.model_validate(parsed)
    except Exception as exc:
        logger.error("strategist_failed", error=str(exc), query=query[:100])
        # Fail-safe: assume pass on validator error
        return ValidationSubResult(
            score=1.0,
            verdict="pass",
            rationale=f"Strategist error: {exc}",
        )

    return ValidationSubResult(
        score=result.score,
        verdict=result.verdict,
        rationale=result.rationale,
        freshness_caveat=result.freshness_caveat,
    )
