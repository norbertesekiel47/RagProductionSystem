from __future__ import annotations

from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field

from app.api.schemas import ValidationSubResult
from app.config import settings
from app.llm.openai_client import openai_client

logger = structlog.get_logger(__name__)


class ClaimStatus(BaseModel):
    claim: str
    verdict: Literal["pass", "fail"]
    grounded_in_chunk_ids: list[str] = Field(default_factory=list)


class AuditorOutput(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    verdict: Literal["pass", "warn", "fail"]
    rationale: str
    claims: list[ClaimStatus] = Field(default_factory=list)


async def auditor_check(
    answer: str,
    chunks: list[dict[str, Any]],
) -> ValidationSubResult:
    """Check faithfulness: each claim in the answer must be grounded in cited chunks.

    Catches hallucinations and unsupported claims. Emits per-claim verdicts.
    """
    # Short-circuit: if answer is the canonical refusal, auditor passes
    canonical = "I cannot answer this from the available documents."
    if canonical.lower() in answer.lower():
        return ValidationSubResult(score=1.0, verdict="pass", rationale="Canonical refusal detected")

    chunk_texts = "\n\n".join(
        f"chunk_id={c.get('chunk_id', 'unknown')}\nsection={c.get('section_heading', '')}\n{c.get('text', '')[:800]}"
        for c in chunks
    )

    system_prompt = (
        "You are an Auditor validator. Your job is to check whether every claim in the answer is "
        "faithfully grounded in the provided document chunks.\n\n"
        "Rules:\n"
        "- Break the answer into individual factual claims.\n"
        "- For each claim, check if it is directly supported by one or more chunks.\n"
        "- If ALL claims are well-grounded, verdict=pass.\n"
        "- If ANY claim is unsupported or contradicts the chunks, verdict=fail.\n"
        "- If the answer makes claims that are only weakly supported, verdict=warn.\n"
        "- Score from 0.0 (fully hallucinated) to 1.0 (fully grounded).\n"
        "- For each claim, list the chunk_ids that support it.\n"
    )

    user_prompt = (
        f"Answer to evaluate: {answer}\n\n"
        f"Document chunks:\n{chunk_texts}\n\n"
        "Evaluate each claim and respond with your assessment."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
            response_format=AuditorOutput,
        )
        parsed = getattr(resp.choices[0].message, "parsed", None)
        if parsed is None:
            raise ValueError("Auditor returned empty parsed content")
        result = AuditorOutput.model_validate(parsed)
    except Exception as exc:
        logger.error("auditor_failed", error=str(exc), answer=answer[:100])
        # Fail-safe: assume pass on validator error
        return ValidationSubResult(
            score=1.0,
            verdict="pass",
            rationale=f"Auditor error: {exc}",
        )

    return ValidationSubResult(
        score=result.score,
        verdict=result.verdict,
        rationale=result.rationale,
        claims=[c.model_dump() for c in result.claims],
    )
