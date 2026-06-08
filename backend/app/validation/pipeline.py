from __future__ import annotations

from typing import Any

import structlog

from app.api.schemas import ValidationResult, ValidationSubResult
from app.config import settings
from app.llm.openai_client import openai_client
from app.validation.auditor import auditor_check
from app.validation.gatekeeper import gatekeeper_check
from app.validation.strategist import strategist_check

logger = structlog.get_logger(__name__)

CANONICAL_REFUSAL = "I cannot answer this from the available documents."


class ValidationOutcome:
    """Result of the validation pipeline."""

    def __init__(
        self,
        status: str,
        answer: str,
        validation: ValidationResult,
        excluded_chunk_ids: list[str] | None = None,
    ) -> None:
        self.status = status
        self.answer = answer
        self.validation = validation
        self.excluded_chunk_ids = excluded_chunk_ids or []


async def _regenerate_answer(
    query: str,
    answer: str,
    chunks: list[dict[str, Any]],
    feedback: str,
    failed_node: str,
    usage_sink: dict[str, object] | None = None,
) -> str:
    """Regenerate the answer once with validator feedback."""
    context_parts: list[str] = []
    for i, chunk in enumerate(chunks, start=1):
        context_parts.append(
            f"[{i}] {chunk.get('section_heading', '')}\n{chunk.get('text', '')}"
        )
    context_block = "\n\n".join(context_parts)

    system_prompt = (
        "You are a helpful assistant that answers questions based ONLY on the provided documents.\n\n"
        "A previous answer failed validation. Use the feedback below to produce a corrected answer.\n"
    )

    user_prompt = (
        f"Question: {query}\n\n"
        f"Previous answer: {answer}\n\n"
        f"Validation feedback ({failed_node}): {feedback}\n\n"
        "Context:\n"
        f"{context_block}\n\n"
        "Instructions:\n"
        "- Answer the question using ONLY the information in the context above.\n"
        f"- If the context does not contain enough information to answer, say exactly: '{CANONICAL_REFUSAL}'\n"
        "- Cite the source numbers [1], [2], etc. inline in your answer.\n"
        "- Keep your answer concise but complete.\n"
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
            usage_sink=usage_sink,
        )
        content = resp.choices[0].message.content or ""
        return content.strip()
    except Exception as exc:
        logger.error("regeneration_failed", error=str(exc))
        return f"{CANONICAL_REFUSAL} (regeneration failed)"


def _filter_chunks(chunks: list[dict[str, Any]], excluded_ids: list[str]) -> list[dict[str, Any]]:
    """Remove excluded chunk IDs from the chunk list."""
    excluded_set = set(excluded_ids)
    return [c for c in chunks if str(c.get("chunk_id", "")) not in excluded_set]


def _build_refusal_validation(
    gatekeeper: ValidationSubResult,
    auditor: ValidationSubResult,
    strategist: ValidationSubResult,
    regeneration_count: int,
    failed_node: str,
) -> ValidationResult:
    """Build a ValidationResult for a refused response."""
    return ValidationResult(
        faithfulness=auditor,
        gatekeeper=gatekeeper,
        auditor=auditor,
        strategist=strategist,
        regeneration_count=regeneration_count,
        failed_node=failed_node,
    )


async def run_validation_pipeline(
    query: str,
    answer: str,
    chunks: list[dict[str, Any]],
    usage_sink: dict[str, object] | None = None,
) -> ValidationOutcome:
    """Run the validation pipeline on a generated answer.

    On first failure, regenerate once with feedback.
    On second failure, return the canonical refusal.
    Uses exactly two LLM call sets (first pass + regeneration/second pass).
    """
    current_answer = answer
    current_chunks = list(chunks)
    regeneration_count = 0
    failed_node: str | None = None
    first_pass_failed_node: str | None = None

    # First pass
    gk1 = await gatekeeper_check(query, current_answer, current_chunks, usage_sink=usage_sink)
    au1: ValidationSubResult | None = None
    st1: ValidationSubResult | None = None
    if gk1.verdict == "fail":
        failed_node = "gatekeeper"
        first_pass_failed_node = "gatekeeper"
        excluded = gk1.excluded_chunk_ids or []
        if excluded:
            current_chunks = _filter_chunks(current_chunks, excluded)
    else:
        au1 = await auditor_check(current_answer, current_chunks, usage_sink=usage_sink)
        if au1.verdict == "fail":
            failed_node = "auditor"
            first_pass_failed_node = "auditor"
        else:
            st1 = await strategist_check(query, current_answer, current_chunks, usage_sink=usage_sink)
            if st1.verdict == "fail":
                failed_node = "strategist"
                first_pass_failed_node = "strategist"

    gk2: ValidationSubResult | None = None
    au2: ValidationSubResult | None = None
    st2: ValidationSubResult | None = None

    if failed_node and regeneration_count == 0:
        # Regenerate once with first-pass feedback (no redundant re-run)
        regeneration_count = 1
        feedback = ""
        if failed_node == "gatekeeper":
            feedback = gk1.rationale
        elif failed_node == "auditor":
            feedback = au1.rationale if au1 else ""
        else:
            feedback = st1.rationale if st1 else ""

        current_answer = await _regenerate_answer(
            query, answer, current_chunks, feedback, failed_node, usage_sink=usage_sink
        )

        # Second pass — results become the final results
        failed_node = None
        gk2 = await gatekeeper_check(query, current_answer, current_chunks, usage_sink=usage_sink)
        if gk2.verdict == "fail":
            failed_node = "gatekeeper"
            excluded = gk2.excluded_chunk_ids or []
            if excluded:
                current_chunks = _filter_chunks(current_chunks, excluded)
        else:
            au2 = await auditor_check(current_answer, current_chunks, usage_sink=usage_sink)
            if au2.verdict == "fail":
                failed_node = "auditor"
            else:
                st2 = await strategist_check(query, current_answer, current_chunks, usage_sink=usage_sink)
                if st2.verdict == "fail":
                    failed_node = "strategist"

    # Use the latest available validator results as final (no third pass).
    # If second pass ran, use it; otherwise fall back to first pass.
    final_gk = gk2 if gk2 is not None else gk1
    final_au = au2 if au2 is not None else au1
    final_st = st2 if st2 is not None else st1

    # If regeneration produced a canonical refusal, preserve the first-pass
    # failure that triggered regeneration so the response reflects what
    # caused the refusal.
    if regeneration_count > 0 and CANONICAL_REFUSAL.lower() in current_answer.lower():
        if first_pass_failed_node == "gatekeeper" and gk1 is not None:
            failed_node = "gatekeeper"
            final_gk = gk1
        elif first_pass_failed_node == "auditor" and au1 is not None:
            failed_node = "auditor"
            final_au = au1
        elif first_pass_failed_node == "strategist" and st1 is not None:
            failed_node = "strategist"
            final_st = st1

    # For the rare case where au/st were never run in either pass,
    # run them once to ensure complete validation data.
    if final_au is None:
        final_au = await auditor_check(current_answer, current_chunks, usage_sink=usage_sink)
    if final_st is None:
        final_st = await strategist_check(query, current_answer, current_chunks, usage_sink=usage_sink)

    # Apply freshness caveat from strategist if present (only on accepted answers)
    if not failed_node and final_st.freshness_caveat and current_answer:
        current_answer = f"{current_answer}\n\nNote: {final_st.freshness_caveat}"

    if failed_node:
        return ValidationOutcome(
            status="refused",
            answer=CANONICAL_REFUSAL,
            validation=_build_refusal_validation(
                gatekeeper=final_gk,
                auditor=final_au,
                strategist=final_st,
                regeneration_count=regeneration_count,
                failed_node=failed_node,
            ),
            excluded_chunk_ids=final_gk.excluded_chunk_ids or [],
        )

    return ValidationOutcome(
        status="accepted",
        answer=current_answer,
        validation=ValidationResult(
            faithfulness=final_au,
            gatekeeper=final_gk,
            auditor=final_au,
            strategist=final_st,
            regeneration_count=regeneration_count,
            failed_node=None,
        ),
        excluded_chunk_ids=final_gk.excluded_chunk_ids or [],
    )
