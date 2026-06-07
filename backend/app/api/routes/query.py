from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.schemas import (
    CitationItem,
    Plan,
    PlanStep,
    QueryRequest,
    QueryResponse,
    RetrieveFilter,
    ValidationResult,
    ValidationSubResult,
)
from app.config import settings
from app.llm.openai_client import openai_client
from app.retrieval.hybrid import hybrid_retrieve

router = APIRouter()

MAX_QUERY_TOKENS = 2000


def _default_access_levels(requested: list[str] | None) -> list[str]:
    if requested is None:
        return ["all_employees"]
    return requested


def _count_tokens_approx(text: str) -> int:
    """Rough token count using whitespace split; good enough for guardrails."""
    return len(text.split())


def _build_grounded_prompt(query: str, chunks: list[dict[str, Any]]) -> str:
    context_parts: list[str] = []
    for i, chunk in enumerate(chunks, start=1):
        context_parts.append(
            f"[{i}] {chunk.get('section_heading', '')}\n{chunk.get('text', '')}"
        )
    context_block = "\n\n".join(context_parts)
    prompt = (
        "You are a helpful assistant that answers questions based ONLY on the provided documents.\n\n"
        f"Question: {query}\n\n"
        "Context:\n"
        f"{context_block}\n\n"
        "Instructions:\n"
        "- Answer the question using ONLY the information in the context above.\n"
        "- If the context does not contain enough information to answer, say exactly:\n"
        "  'I cannot answer this from the available documents.'\n"
        "- Cite the source numbers [1], [2], etc. inline in your answer.\n"
        "- Keep your answer concise but complete.\n"
    )
    return prompt


def _extract_citations_from_answer(answer: str, chunks: list[dict[str, Any]]) -> list[CitationItem]:
    """Map citation markers in the answer back to chunk metadata."""
    cited_indices: set[int] = set()
    import re
    for match in re.finditer(r"\[(\d+)\]", answer):
        try:
            idx = int(match.group(1))
            if 1 <= idx <= len(chunks):
                cited_indices.add(idx)
        except ValueError:
            continue

    # If no inline citations found, cite all used chunks
    if not cited_indices:
        cited_indices = set(range(1, len(chunks) + 1))

    citations: list[CitationItem] = []
    seen_chunk_ids: set[str] = set()
    for idx in sorted(cited_indices):
        chunk = chunks[idx - 1]
        cid = str(chunk.get("chunk_id", ""))
        if cid in seen_chunk_ids:
            continue
        seen_chunk_ids.add(cid)
        citations.append(
            CitationItem(
                chunk_id=cid,
                document_id=str(chunk.get("document_id", "")),
                document_filename=str(chunk.get("document_filename", "")),
                section_heading=str(chunk.get("section_heading", "")),
                page_number=chunk.get("page_number") if chunk.get("page_number") is not None else None,
                version=int(chunk.get("version", 1)),
                access_level=(
                    str(chunk.get("access_level", "all_employees"))
                    if chunk.get("access_level") is not None
                    else None
                ),
            )
        )
    return citations


def _build_refusal_response(query: str, latency_ms: int, reason: str) -> QueryResponse:
    return QueryResponse(
        status="refused",
        answer=f"I cannot answer this from the available documents. {reason}".strip(),
        refusal_reason=reason,
        citations=[],
        plan=Plan(query_type="single_lookup", steps=[PlanStep(action="retrieve")]),
        query_log_id=str(uuid.uuid4()),
        latency_ms=latency_ms,
        validation=ValidationResult(
            gatekeeper=ValidationSubResult(verdict="pass", rationale=""),
            auditor=ValidationSubResult(verdict="pass", rationale=""),
            strategist=ValidationSubResult(verdict="pass", rationale=""),
            regeneration_count=0,
            failed_node=None,
        ),
    )


@router.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest) -> QueryResponse:
    start_time = time.time()

    # Validate query presence and non-emptiness
    if not hasattr(request, "query") or request.query is None:
        raise HTTPException(status_code=422, detail="query is required")

    if not request.query.strip():
        raise HTTPException(status_code=422, detail="query must be a non-empty string")

    # Token length guard
    token_count = _count_tokens_approx(request.query)
    if token_count > MAX_QUERY_TOKENS:
        raise HTTPException(
            status_code=422,
            detail=f"query exceeds maximum length (~{MAX_QUERY_TOKENS} tokens)",
        )

    # Normalize filters
    filters = request.filters or RetrieveFilter()
    access_levels = _default_access_levels(filters.access_levels)
    if access_levels == []:
        raise HTTPException(status_code=422, detail="access_levels must not be empty")

    filter_dict: dict[str, object] = {
        "access_levels": access_levels,
        "include_superseded": filters.include_superseded,
    }
    if filters.departments is not None:
        filter_dict["departments"] = filters.departments
    if filters.updated_after is not None:
        filter_dict["updated_after"] = filters.updated_after

    # Retrieve top-K chunks
    retrieve_result = await hybrid_retrieve(
        request.query,
        top_k=8,
        filters=filter_dict,
        rerank=True,
    )

    raw_results = retrieve_result["results"]
    assert isinstance(raw_results, list)

    if not raw_results:
        latency_ms = int((time.time() - start_time) * 1000)
        return _build_refusal_response(
            request.query, latency_ms, "No relevant documents found."
        )

    # Build grounded prompt
    prompt = _build_grounded_prompt(request.query, raw_results)

    # Generate answer
    messages = [
        {"role": "system", "content": "You are a concise, factual assistant."},
        {"role": "user", "content": prompt},
    ]

    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
        )
        answer = resp.choices[0].message.content or ""
    except Exception:
        latency_ms = int((time.time() - start_time) * 1000)
        return _build_refusal_response(
            request.query, latency_ms, "Generation service unavailable."
        )

    latency_ms = int((time.time() - start_time) * 1000)

    # Determine status
    status = "answered"
    refusal_reason = None
    canonical_refusal = "I cannot answer this from the available documents."
    if canonical_refusal.lower() in answer.lower():
        status = "refused"
        refusal_reason = answer.replace(canonical_refusal, "").strip()
        if not refusal_reason:
            refusal_reason = "Insufficient information in retrieved documents."

    # Build citations
    citations = _extract_citations_from_answer(answer, raw_results)
    if status == "answered" and not citations:
        # Fallback: cite all retrieved chunks if the LLM forgot markers
        citations = _extract_citations_from_answer("", raw_results)

    # Strip inline citation markers from the final answer text for cleanliness
    import re
    clean_answer = re.sub(r"\[\d+\]", "", answer).strip()

    query_log_id = str(uuid.uuid4())

    return QueryResponse(
        status=status,
        answer=clean_answer if status == "answered" else answer.strip(),
        clarification_question=None,
        refusal_reason=refusal_reason,
        citations=citations,
        plan=Plan(
            query_type="single_lookup",
            steps=[PlanStep(action="retrieve", input=request.query)],
        ),
        query_log_id=query_log_id,
        latency_ms=latency_ms,
        validation=ValidationResult(
            gatekeeper=ValidationSubResult(verdict="pass", rationale=""),
            auditor=ValidationSubResult(verdict="pass", rationale=""),
            strategist=ValidationSubResult(verdict="pass", rationale=""),
            regeneration_count=0,
            failed_node=None,
        ),
    )
