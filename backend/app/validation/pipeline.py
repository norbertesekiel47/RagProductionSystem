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
) -> ValidationOutcome:
    """Run the validation pipeline on a generated answer.

    On first failure, regenerate once with feedback.
    On second failure, return the canonical refusal.
    """
    current_answer = answer
    current_chunks = list(chunks)
    regeneration_count = 0
    failed_node: str | None = None

    # First pass
    gk = await gatekeeper_check(query, current_answer, current_chunks)
    if gk.verdict == "fail":
        failed_node = "gatekeeper"
        excluded = gk.excluded_chunk_ids or []
        if excluded:
            current_chunks = _filter_chunks(current_chunks, excluded)
    else:
        au = await auditor_check(current_answer, current_chunks)
        if au.verdict == "fail":
            failed_node = "auditor"
        else:
            st = await strategist_check(query, current_answer, current_chunks)
            if st.verdict == "fail":
                failed_node = "strategist"

    if failed_node and regeneration_count == 0:
        # Regenerate once with feedback
        regeneration_count = 1
        feedback = ""
        if failed_node == "gatekeeper":
            feedback = gk.rationale
        elif failed_node == "auditor":
            au_first = await auditor_check(current_answer, current_chunks)
            feedback = au_first.rationale
        else:
            st_first = await strategist_check(query, current_answer, current_chunks)
            feedback = st_first.rationale

        current_answer = await _regenerate_answer(
            query, answer, current_chunks, feedback, failed_node
        )

        # Second pass
        failed_node = None
        gk = await gatekeeper_check(query, current_answer, current_chunks)
        if gk.verdict == "fail":
            failed_node = "gatekeeper"
            excluded = gk.excluded_chunk_ids or []
            if excluded:
                current_chunks = _filter_chunks(current_chunks, excluded)
        else:
            au = await auditor_check(current_answer, current_chunks)
            if au.verdict == "fail":
                failed_node = "auditor"
            else:
                st = await strategist_check(query, current_answer, current_chunks)
                if st.verdict == "fail":
                    failed_node = "strategist"

    # Build final validation result
    final_gk = await gatekeeper_check(query, current_answer, current_chunks)
    final_au = await auditor_check(current_answer, current_chunks)
    final_st = await strategist_check(query, current_answer, current_chunks)

    # Apply freshness caveat from strategist if present
    if final_st.freshness_caveat and current_answer:
        current_answer = f"{current_answer}\n\nNote: {final_st.freshness_caveat}"

    if failed_node:
        refusal_text = CANONICAL_REFUSAL
        if failed_node == "auditor":
            refusal_text = f"{CANONICAL_REFUSAL} ({final_au.rationale})"
        elif failed_node == "gatekeeper":
            refusal_text = f"{CANONICAL_REFUSAL} ({final_gk.rationale})"
        elif failed_node == "strategist":
            refusal_text = f"{CANONICAL_REFUSAL} ({final_st.rationale})"

        return ValidationOutcome(
            status="refused",
            answer=refusal_text,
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
