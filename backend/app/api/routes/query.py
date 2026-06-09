from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import structlog
from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.process_db import read_trace
from app.api.schemas import (
    CitationItem,
    EvaluationInline,
    JudgeResult,
    Plan,
    PlanStep,
    QueryRequest,
    QueryResponse,
    RetrieveFilter,
    ValidationResult,
    ValidationSubResult,
)
from app.config import settings
from app.db import async_session
from app.evaluation.judges import run_judges
from app.evaluation.sampler import trigger_judge_sampling
from app.evaluation.token_tracker import TokenUsage
from app.llm.openai_client import openai_client
from app.models.evaluation import Evaluation
from app.models.query_log import QueryLog
from app.reasoning.planner import PlannerTransientError
from app.reasoning.router import RouteType, classify_route, execute_route
from app.validation.pipeline import run_validation_pipeline

router = APIRouter()

MAX_QUERY_TOKENS = 2000
MAX_RETRIES = 3
TRANSIENT_STATUS_CODES = {429, 503}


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


CANONICAL_REFUSAL = "I cannot answer this from the available documents."


def _build_refusal_response(
    query: str,
    latency_ms: int,
    reason: str,
    plan: Plan | None = None,
    query_log_id: str | None = None,
    validation: ValidationResult | None = None,
    failed_node: str | None = None,
) -> QueryResponse:
    used_plan = plan or Plan(query_type="single_lookup", steps=[PlanStep(action="retrieve")])
    used_validation = validation or ValidationResult(
        gatekeeper=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
        auditor=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
        strategist=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
        regeneration_count=0,
        failed_node=failed_node,
    )
    return QueryResponse(
        status="refused",
        answer=CANONICAL_REFUSAL,
        refusal_reason=reason,
        citations=[],
        plan=used_plan,
        query_log_id=query_log_id or str(uuid.uuid4()),
        latency_ms=latency_ms,
        validation=used_validation,
    )


async def _write_query_log(
    query_log_id: str,
    query_text: str,
    status: str,
    response_text: str | None,
    plan: Plan | None,
    citations: list[CitationItem],
    validation: ValidationResult | None,
    latency_ms: int,
    token_usage: TokenUsage,
) -> None:
    """Persist a query log row to the database."""
    try:
        async with async_session() as session:
            log = QueryLog(
                id=uuid.UUID(query_log_id),
                query_text=query_text,
                plan_json=plan.model_dump() if plan else None,
                retrieved_chunk_ids=[uuid.UUID(c.chunk_id) for c in citations if c.chunk_id] if citations else None,
                response_text=response_text,
                validation_json=validation.model_dump() if validation else None,
                latency_ms=latency_ms,
                token_usage_json=token_usage.to_json(),
                cost_usd=round(token_usage.compute_cost(), 5),
                status=status,
            )
            await session.merge(log)
            await session.commit()
    except Exception as exc:
        logger = structlog.get_logger(__name__)
        logger.error("query_log_persist_failed", error=str(exc), query_log_id=query_log_id)


async def _persist_evaluations(
    query_log_id: str,
    judge_results: list[dict[str, Any]],
) -> None:
    """Persist evaluation rows linked to a query log."""
    try:
        async with async_session() as session:
            for result in judge_results:
                ev = Evaluation(
                    query_log_id=uuid.UUID(query_log_id),
                    judge_name=result["judge_name"],
                    score=result["score"],
                    verdict=result["verdict"],
                    rationale=result["rationale"],
                )
                session.add(ev)
            await session.commit()
    except Exception as exc:
        logger = structlog.get_logger(__name__)
        logger.error("evaluation_persist_failed", error=str(exc), query_log_id=query_log_id)



class GeneratorTransientError(Exception):
    """Raised when all retries on a transient OpenAI error are exhausted."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.status_code = 503


async def _generate_with_retry(
    messages: list[dict[str, str]],
    model: str | None = None,
    usage_sink: dict[str, object] | None = None,
) -> str:
    """Generate an answer with bounded retry on transient OpenAI errors."""
    used_model = model or settings.GENERATION_MODEL
    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = await openai_client.chat_completion(
                messages=messages,
                model=used_model,
                usage_sink=usage_sink,
            )
            content = resp.choices[0].message.content or ""
            return content
        except Exception as exc:
            last_exc = exc
            is_transient = False
            if (
                (hasattr(exc, "status_code") and exc.status_code in TRANSIENT_STATUS_CODES)
                or (hasattr(exc, "code") and exc.code in TRANSIENT_STATUS_CODES)
            ):
                is_transient = True
            else:
                cause = getattr(exc, "__cause__", None) or exc
                if hasattr(cause, "status_code") and cause.status_code in TRANSIENT_STATUS_CODES:
                    is_transient = True

            if not is_transient or attempt >= MAX_RETRIES:
                break
            await asyncio.sleep(2**attempt)

    # If the last failure was transient and we exhausted retries, surface 503
    if last_exc and (hasattr(last_exc, "status_code") and last_exc.status_code in TRANSIENT_STATUS_CODES):
        raise GeneratorTransientError(
            f"Generation failed after {MAX_RETRIES} attempts due to transient LLM error: {last_exc}"
        ) from last_exc

    raise last_exc or Exception("Generation failed after retries")


async def _run_inline_judges(
    query_log_id: str,
    query_text: str,
    answer: str,
    chunks: list[dict[str, Any]] | None,
) -> EvaluationInline | None:
    """Run all five judges inline and persist results; return inline payload."""
    all_judges = ["faithfulness", "relevance", "completeness", "conciseness", "tone"]
    try:
        judge_results = await run_judges(
            query=query_text,
            answer=answer,
            chunks=chunks,
            judges=all_judges,
        )
    except Exception:
        return None
    await _persist_evaluations(query_log_id, judge_results)
    return EvaluationInline(
        judges=[
            JudgeResult(
                judge_name=r["judge_name"],
                score=r["score"],
                verdict=r["verdict"],
                rationale=r["rationale"],
            )
            for r in judge_results
        ]
    )


async def _execute_query(
    request: QueryRequest,
    background_tasks: BackgroundTasks,
    force_judge: bool = False,
) -> QueryResponse:
    start_time = time.time()
    token_usage = TokenUsage()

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

    # Generate query_log_id early so agents can record steps
    query_log_id = str(uuid.uuid4())

    # Insert a stub query_log row immediately so agent FKs succeed
    await _write_query_log(
        query_log_id=query_log_id,
        query_text=request.query,
        status="in_progress",
        response_text="",
        plan=None,
        citations=[],
        validation=None,
        latency_ms=0,
        token_usage=token_usage,
    )

    # Classify route via reasoning engine
    try:
        route_type, plan = await classify_route(request.query, usage_sink=token_usage.planner.__dict__)
    except PlannerTransientError as exc:
        raise HTTPException(
            status_code=503,
            detail={"detail": str(exc)},
        ) from exc

    # Handle clarify route
    if route_type == RouteType.CLARIFY:
        latency_ms = int((time.time() - start_time) * 1000)
        response_plan = Plan(
            query_type=plan.query_type,
            requires_multi_agent=False,
            steps=[
                PlanStep(
                    action=s.action,
                    index=s.index,
                    input=s.args.get("query") if s.args else None,
                    args=s.args,
                    depends_on=s.depends_on,
                )
                for s in plan.steps
            ],
            clarification_needed=plan.clarification_needed,
        )
        validation = ValidationResult(
            gatekeeper=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
            auditor=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
            strategist=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
            regeneration_count=0,
            failed_node=None,
        )
        clarify_text = plan.clarification_needed or "Could you clarify your question?"
        await _write_query_log(
            query_log_id=query_log_id,
            query_text=request.query,
            status="clarify",
            response_text=clarify_text,
            plan=response_plan,
            citations=[],
            validation=validation,
            latency_ms=latency_ms,
            token_usage=token_usage,
        )
        eval_inline = None
        if force_judge:
            eval_inline = await _run_inline_judges(
                query_log_id, request.query, clarify_text or "", None
            )
        if not force_judge:
            background_tasks.add_task(
                trigger_judge_sampling,
                query_log_id,
                request.query,
                clarify_text,
                None,
                force=False,
            )
        return QueryResponse(
            status="clarify",
            answer=None,
            clarification_question=clarify_text,
            refusal_reason=None,
            citations=[],
            plan=response_plan,
            query_log_id=query_log_id,
            latency_ms=latency_ms,
            validation=validation,
            evaluation=eval_inline,
        )

    # Handle cannot_answer route
    if route_type == RouteType.CANNOT_ANSWER:
        latency_ms = int((time.time() - start_time) * 1000)
        response_plan = Plan(
            query_type=plan.query_type,
            requires_multi_agent=False,
            steps=[
                PlanStep(
                    action=s.action,
                    index=s.index,
                    input=s.args.get("query") if s.args else None,
                    args=s.args,
                    depends_on=s.depends_on,
                )
                for s in plan.steps
            ],
            clarification_needed=plan.clarification_needed,
        )
        response = _build_refusal_response(
            request.query,
            latency_ms,
            "The query is outside the scope of available documents.",
            plan=response_plan,
            query_log_id=query_log_id,
            failed_node="router_cannot_answer",
        )
        await _write_query_log(
            query_log_id=query_log_id,
            query_text=request.query,
            status="refused",
            response_text=response.answer,
            plan=response_plan,
            citations=[],
            validation=response.validation,
            latency_ms=latency_ms,
            token_usage=token_usage,
        )
        eval_inline = None
        if force_judge:
            eval_inline = await _run_inline_judges(
                query_log_id, request.query, response.answer or "", None
            )
        if not force_judge:
            background_tasks.add_task(
                trigger_judge_sampling,
                query_log_id,
                request.query,
                response.answer or "",
                None,
                force=False,
            )
        if eval_inline is not None:
            return QueryResponse(
                status=response.status,
                answer=response.answer,
                clarification_question=response.clarification_question,
                refusal_reason=response.refusal_reason,
                citations=response.citations,
                plan=response.plan,
                query_log_id=response.query_log_id,
                latency_ms=response.latency_ms,
                validation=response.validation,
                evaluation=eval_inline,
            )
        return response

    # Execute the route (single_lookup, multi_step, multi_agent)
    route_result = await execute_route(
        request.query,
        route_type,
        plan,
        default_filters=filter_dict,
        query_log_id=query_log_id,
        usage_sink=token_usage.embedding.__dict__,
    )

    # Update requires_multi_agent based on actual agent trace
    try:
        trace = await read_trace(uuid.UUID(query_log_id))
        actual_agent_names = {t.agent_name for t in trace}
        actual_requires_multi_agent = len(actual_agent_names) >= 2
    except Exception:
        actual_requires_multi_agent = plan.requires_multi_agent if route_type == RouteType.MULTI_AGENT else False

    # Handle multi_agent route directly — synthesis already produced answer
    if route_type == RouteType.MULTI_AGENT:
        final_answer = route_result.get("final_answer", "")
        raw_citations = route_result.get("citations", [])
        error = route_result.get("error")
        status = route_result.get("status", "answered")

        latency_ms = int((time.time() - start_time) * 1000)

        response_plan = Plan(
            query_type=plan.query_type,
            requires_multi_agent=actual_requires_multi_agent,
            steps=[
                PlanStep(
                    action=s.action,
                    index=s.index,
                    input=s.args.get("query") if s.args else None,
                    args=s.args,
                    depends_on=s.depends_on,
                )
                for s in plan.steps
            ],
            clarification_needed=plan.clarification_needed,
        )

        if status == "refused" or not final_answer:
            response = _build_refusal_response(
                request.query,
                latency_ms,
                error or "No relevant documents found.",
                plan=response_plan,
                query_log_id=query_log_id,
                failed_node="strategist" if error else "auditor",
            )
            await _write_query_log(
                query_log_id=query_log_id,
                query_text=request.query,
                status="refused",
                response_text=response.answer,
                plan=response_plan,
                citations=[],
                validation=response.validation,
                latency_ms=latency_ms,
                token_usage=token_usage,
            )
            return response

        # Deduplicate citations
        _seen: set[str] = set()
        _deduped: list[dict[str, Any]] = []
        for item in raw_citations:
            cid = str(item.get("chunk_id", ""))
            if cid and cid not in _seen:
                _seen.add(cid)
                _deduped.append(item)

        # Run validation pipeline (unless disabled)
        if settings.VALIDATION_ENABLED:
            validation_outcome = await run_validation_pipeline(
                query=request.query,
                answer=final_answer,
                chunks=_deduped,
                usage_sink=token_usage.validator.__dict__,
            )

            # Filter out excluded chunks from citations
            if validation_outcome.excluded_chunk_ids:
                _deduped = [
                    c for c in _deduped
                    if str(c.get("chunk_id", "")) not in validation_outcome.excluded_chunk_ids
                ]

            final_answer = validation_outcome.answer
            final_validation = validation_outcome.validation

            # Determine final status
            final_status = "answered"
            refusal_reason = None
            canonical_refusal = "I cannot answer this from the available documents."
            if validation_outcome.status == "refused" or canonical_refusal.lower() in final_answer.lower():
                final_status = "refused"
                refusal_reason = final_validation.failed_node or "Validation failed"
        else:
            final_status = "answered"
            refusal_reason = None
            canonical_refusal = "I cannot answer this from the available documents."
            if canonical_refusal.lower() in final_answer.lower():
                final_status = "refused"
                refusal_reason = final_answer.replace(canonical_refusal, "").strip()
                if not refusal_reason:
                    refusal_reason = "Insufficient information in retrieved documents."
            final_validation = ValidationResult(
                gatekeeper=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
                auditor=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
                strategist=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
                regeneration_count=0,
                failed_node=None,
            )

        citations = _extract_citations_from_answer(final_answer, _deduped)
        if final_status == "answered" and not citations:
            citations = _extract_citations_from_answer("", _deduped)

        clean_answer = re.sub(r"\[\d+\]", "", final_answer).strip()

        # Write query log first so evaluations can FK-reference it
        await _write_query_log(
            query_log_id=query_log_id,
            query_text=request.query,
            status=final_status,
            response_text=clean_answer if final_status == "answered" else final_answer.strip(),
            plan=response_plan,
            citations=citations,
            validation=final_validation,
            latency_ms=latency_ms,
            token_usage=token_usage,
        )

        # Run inline judges when force_judge=true
        evaluation_inline: EvaluationInline | None = None
        if force_judge:
            evaluation_inline = await _run_inline_judges(
                query_log_id,
                request.query,
                clean_answer if final_status == "answered" else final_answer.strip(),
                _deduped,
            )
        if not force_judge:
            background_tasks.add_task(
                trigger_judge_sampling,
                query_log_id,
                request.query,
                clean_answer if final_status == "answered" else final_answer.strip(),
                _deduped,
                force=False,
            )

        return QueryResponse(
            status=final_status,
            answer=clean_answer if final_status == "answered" else final_answer.strip(),
            clarification_question=None,
            refusal_reason=refusal_reason,
            citations=citations,
            plan=response_plan,
            query_log_id=query_log_id,
            latency_ms=latency_ms,
            validation=final_validation,
            evaluation=evaluation_inline,
        )

    # Extract retrieved chunks from step outputs (single_lookup / multi_step)
    raw_results: list[dict[str, Any]] = []
    step_outputs = route_result.get("step_outputs", {})
    for _step_idx, output in step_outputs.items():
        if isinstance(output, dict) and "results" in output:
            results_list = output["results"]
            if isinstance(results_list, list):
                for item in results_list:
                    if isinstance(item, dict) and "chunk_id" in item:
                        raw_results.append(item)

    # Deduplicate by chunk_id
    seen_ids: set[str] = set()
    deduped_results: list[dict[str, Any]] = []
    for item in raw_results:
        cid = str(item.get("chunk_id", ""))
        if cid and cid not in seen_ids:
            seen_ids.add(cid)
            deduped_results.append(item)

    # Build response plan object
    response_plan = Plan(
        query_type=plan.query_type,
        requires_multi_agent=actual_requires_multi_agent,
        steps=[
            PlanStep(
                action=s.action,
                index=s.index,
                input=s.args.get("query") if s.args else None,
                args=s.args,
                depends_on=s.depends_on,
            )
            for s in plan.steps
        ],
        clarification_needed=plan.clarification_needed,
    )

    # Check if any step was a calculator/sql with a computed result
    computed_value: Any | None = None
    for output in step_outputs.values():
        if isinstance(output, dict):
            if output.get("tool") == "calc" and output.get("status") == "ok":
                computed_value = output.get("result")
            if output.get("tool") == "sql" and output.get("status") == "ok":
                rows = output.get("rows", [])
                if rows:
                    computed_value = rows
            if output.get("tool") == "calculator" and output.get("status") == "ok":
                computed_value = output.get("result")

    # If no chunks retrieved AND no computed value, refuse
    if not deduped_results and computed_value is None:
        latency_ms = int((time.time() - start_time) * 1000)
        response = _build_refusal_response(
            request.query,
            latency_ms,
            "No relevant documents found.",
            plan=response_plan,
            query_log_id=query_log_id,
            failed_node="auditor",
        )
        await _write_query_log(
            query_log_id=query_log_id,
            query_text=request.query,
            status="refused",
            response_text=response.answer,
            plan=response_plan,
            citations=[],
            validation=response.validation,
            latency_ms=latency_ms,
            token_usage=token_usage,
        )
        eval_inline = None
        if force_judge:
            eval_inline = await _run_inline_judges(
                query_log_id, request.query, response.answer or "", None
            )
        if not force_judge:
            background_tasks.add_task(
                trigger_judge_sampling,
                query_log_id,
                request.query,
                response.answer or "",
                None,
                force=False,
            )
        if eval_inline is not None:
            return QueryResponse(
                status=response.status,
                answer=response.answer,
                clarification_question=response.clarification_question,
                refusal_reason=response.refusal_reason,
                citations=response.citations,
                plan=response.plan,
                query_log_id=response.query_log_id,
                latency_ms=response.latency_ms,
                validation=response.validation,
                evaluation=eval_inline,
            )
        return response

    # Build grounded prompt
    if deduped_results:
        prompt = _build_grounded_prompt(request.query, deduped_results)
    elif computed_value is not None:
        prompt = (
            f"Question: {request.query}\n\n"
            f"Computed value from tools: {computed_value}\n\n"
            "Answer the question using the computed value above. "
            "Include the exact computed value in your answer.\n"
        )
    else:
        prompt = f"Question: {request.query}\n\nAnswer the question factually.\n"

    # If a numeric result was computed, augment the prompt
    if computed_value is not None:
        prompt += f"\n\nComputed value from tools: {computed_value}\n"
        prompt += "Include this exact computed value in your answer.\n"

    # Generate answer with retry
    messages = [
        {"role": "system", "content": "You are a concise, factual assistant."},
        {"role": "user", "content": prompt},
    ]

    try:
        answer = await _generate_with_retry(messages, usage_sink=token_usage.generator.__dict__)
    except GeneratorTransientError as exc:
        raise HTTPException(
            status_code=503,
            detail={"detail": str(exc)},
        ) from exc
    except Exception:
        latency_ms = int((time.time() - start_time) * 1000)
        response = _build_refusal_response(
            request.query,
            latency_ms,
            "Generation service unavailable.",
            plan=response_plan,
            query_log_id=query_log_id,
            failed_node="strategist",
        )
        await _write_query_log(
            query_log_id=query_log_id,
            query_text=request.query,
            status="refused",
            response_text=response.answer,
            plan=response_plan,
            citations=[],
            validation=response.validation,
            latency_ms=latency_ms,
            token_usage=token_usage,
        )
        eval_inline = None
        if force_judge:
            eval_inline = await _run_inline_judges(
                query_log_id, request.query, response.answer or "", None
            )
        if not force_judge:
            background_tasks.add_task(
                trigger_judge_sampling,
                query_log_id,
                request.query,
                response.answer or "",
                None,
                force=False,
            )
        if eval_inline is not None:
            return QueryResponse(
                status=response.status,
                answer=response.answer,
                clarification_question=response.clarification_question,
                refusal_reason=response.refusal_reason,
                citations=response.citations,
                plan=response.plan,
                query_log_id=response.query_log_id,
                latency_ms=response.latency_ms,
                validation=response.validation,
                evaluation=eval_inline,
            )
        return response

    latency_ms = int((time.time() - start_time) * 1000)

    # Run validation pipeline (unless disabled)
    if settings.VALIDATION_ENABLED:
        validation_outcome = await run_validation_pipeline(
            query=request.query,
            answer=answer,
            chunks=deduped_results,
            usage_sink=token_usage.validator.__dict__,
        )

        # Filter out excluded chunks from citations
        if validation_outcome.excluded_chunk_ids:
            deduped_results = [
                c for c in deduped_results
                if str(c.get("chunk_id", "")) not in validation_outcome.excluded_chunk_ids
            ]

        final_answer = validation_outcome.answer
        final_validation = validation_outcome.validation

        # Determine final status
        final_status = "answered"
        refusal_reason = None
        canonical_refusal = "I cannot answer this from the available documents."
        if validation_outcome.status == "refused" or canonical_refusal.lower() in final_answer.lower():
            final_status = "refused"
            if final_validation.failed_node is None:
                # LLM self-refused before any validator failed; default to auditor
                final_validation = ValidationResult(
                    faithfulness=final_validation.faithfulness,
                    gatekeeper=final_validation.gatekeeper,
                    auditor=final_validation.auditor,
                    strategist=final_validation.strategist,
                    regeneration_count=final_validation.regeneration_count,
                    failed_node="auditor",
                )
            refusal_reason = final_validation.failed_node or "Validation failed"
    else:
        final_answer = answer
        final_status = "answered"
        refusal_reason = None
        canonical_refusal = "I cannot answer this from the available documents."
        if canonical_refusal.lower() in final_answer.lower():
            final_status = "refused"
            refusal_reason = final_answer.replace(canonical_refusal, "").strip()
            if not refusal_reason:
                refusal_reason = "Insufficient information in retrieved documents."
        final_validation = ValidationResult(
            gatekeeper=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
            auditor=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
            strategist=ValidationSubResult(score=1.0, verdict="pass", rationale=""),
            regeneration_count=0,
            failed_node="auditor" if final_status == "refused" else None,
        )

    # Build citations from the final answer
    citations = _extract_citations_from_answer(final_answer, deduped_results)
    if final_status == "answered" and not citations:
        # Fallback: cite all retrieved chunks if the LLM forgot markers
        citations = _extract_citations_from_answer("", deduped_results)

    # Strip inline citation markers from the final answer text for cleanliness
    clean_answer = re.sub(r"\[\d+\]", "", final_answer).strip()

    # Write query log first so evaluations can FK-reference it
    await _write_query_log(
        query_log_id=query_log_id,
        query_text=request.query,
        status=final_status,
        response_text=clean_answer if final_status == "answered" else final_answer.strip(),
        plan=response_plan,
        citations=citations,
        validation=final_validation,
        latency_ms=latency_ms,
        token_usage=token_usage,
    )

    # Run inline judges when force_judge=true
    eval_inline = None
    if force_judge:
        eval_inline = await _run_inline_judges(
            query_log_id,
            request.query,
            clean_answer if final_status == "answered" else final_answer.strip(),
            deduped_results,
        )
    if not force_judge:
        background_tasks.add_task(
            trigger_judge_sampling,
            query_log_id,
            request.query,
            clean_answer if final_status == "answered" else final_answer.strip(),
            deduped_results,
            force=False,
        )

    return QueryResponse(
        status=final_status,
        answer=clean_answer if final_status == "answered" else final_answer.strip(),
        clarification_question=None,
        refusal_reason=refusal_reason,
        citations=citations,
        plan=response_plan,
        query_log_id=query_log_id,
        latency_ms=latency_ms,
        validation=final_validation,
        evaluation=eval_inline,
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    """Format a Server-Sent Events frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _chunk_answer(text: str) -> list[str]:
    """Split the validated answer into incremental word chunks for streamed rendering.

    Concatenating the chunks reproduces the original text exactly.
    """
    if not text:
        return []
    words = text.split(" ")
    return [word + (" " if i < len(words) - 1 else "") for i, word in enumerate(words)]


async def _stream_query_response(resp: QueryResponse) -> AsyncIterator[bytes]:
    """Stream an already-validated QueryResponse as SSE: token events then a final done event.

    The full pipeline (retrieve -> reason -> generate -> validate) has already run, so only
    validated text is ever streamed to the client.
    """
    text = resp.answer or resp.refusal_reason or resp.clarification_question or ""
    for chunk in _chunk_answer(text):
        yield _sse("token", {"text": chunk}).encode("utf-8")
        await asyncio.sleep(0.02)
    yield _sse("done", resp.model_dump(mode="json")).encode("utf-8")


@router.post("/query", response_model=None)
async def query(
    request: QueryRequest,
    background_tasks: BackgroundTasks,
    force_judge: bool = False,
) -> QueryResponse | StreamingResponse:
    """Answer a query. With stream=true, the validated answer streams as text/event-stream."""
    result = await _execute_query(request, background_tasks, force_judge)
    if request.stream:
        return StreamingResponse(
            _stream_query_response(result),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return result
