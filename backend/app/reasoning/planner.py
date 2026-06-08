from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field

from app.config import settings
from app.llm.openai_client import openai_client

logger = structlog.get_logger(__name__)

MAX_RETRIES = 3
TRANSIENT_STATUS_CODES = {429, 503}


class QueryPlanStep(BaseModel):
    index: int
    action: Literal["retrieve", "calc", "sql", "synthesize"]
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[int] | None = None


class QueryPlan(BaseModel):
    query_type: Literal["single_lookup", "multi_step", "multi_agent", "clarify", "cannot_answer"]
    requires_multi_agent: bool = False
    steps: list[QueryPlanStep] = Field(default_factory=list)
    clarification_needed: str | None = None


class PlannerTransientError(Exception):
    """Raised when all retries on a transient OpenAI error are exhausted."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.status_code = 503


async def _call_planner_llm(
    query: str,
    usage_sink: dict[str, object] | None = None,
) -> QueryPlan:
    """Call the LLM with JSON mode to produce a query plan."""
    system_prompt = (
        "You are a query planner for a document retrieval system. "
        "Given a user question, produce a step-by-step plan to answer it.\n\n"
        "Available actions:\n"
        "- retrieve: search documents for relevant information. Args: {\"query\": \"...\"}\n"
        "- calc: perform a numeric calculation using retrieved facts. Args: {\"expression\": \"...\"}\n"
        "- sql: run a read-only SQL query against the document database. Args: {\"sql\": \"...\"}\n"
        "- synthesize: compose a final answer from previous steps. Args: {\"prompt\": \"...\"}\n\n"
        "Rules:\n"
        "- Use 'single_lookup' for simple factual questions answerable by one retrieval.\n"
        "- Use 'multi_step' for questions needing multiple retrievals or calculations.\n"
        "- Use 'multi_agent' only for cross-domain comparisons requiring separate agents.\n"
        "- Use 'clarify' if the question is ambiguous and needs user clarification.\n"
        "- Use 'cannot_answer' if the question is completely unrelated to available documents.\n"
        "- Steps must be acyclic; depends_on references prior step indices.\n"
        "- If clarification_needed is set, steps may be empty.\n\n"
        "Return ONLY a JSON object matching this schema:\n"
        "{\n"
        '  "query_type": "single_lookup" | "multi_step" | "multi_agent" | "clarify" | "cannot_answer",\n'
        '  "requires_multi_agent": boolean,\n'
        '  "steps": [\n'
        '    {\n'
        '      "index": integer,\n'
        '      "action": "retrieve" | "calc" | "sql" | "synthesize",\n'
        '      "args": object,\n'
        '      "depends_on": [integer] | null\n'
        "    }\n"
        "  ],\n"
        '  "clarification_needed": string | null\n'
        "}\n"
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Question: {query}"},
    ]

    start = time.time()
    resp = await openai_client.client.chat.completions.create(  # type: ignore[call-overload]
        model=settings.GENERATION_MODEL,
        messages=messages,
        response_format={"type": "json_object"},
    )
    latency_ms = (time.time() - start) * 1000

    content = resp.choices[0].message.content or ""
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Planner returned invalid JSON: {exc}") from exc

    plan = QueryPlan.model_validate(parsed)

    usage = getattr(resp, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
    completion_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
    if usage_sink is not None:
        from typing import cast
        usage_sink["input_tokens"] = cast(int, usage_sink.get("input_tokens", 0)) + prompt_tokens
        usage_sink["output_tokens"] = cast(int, usage_sink.get("output_tokens", 0)) + completion_tokens
    logger.info(
        "planner_llm_call",
        latency_ms=round(latency_ms, 2),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        query_type=plan.query_type,
        steps_count=len(plan.steps),
    )
    return plan


def _is_transient_openai_error(exc: Exception) -> bool:
    """Detect whether an exception represents a transient OpenAI error."""
    if hasattr(exc, "status_code") and exc.status_code in TRANSIENT_STATUS_CODES:
        return True
    if hasattr(exc, "code") and exc.code in TRANSIENT_STATUS_CODES:
        return True
    cause = getattr(exc, "__cause__", None) or exc
    return hasattr(cause, "status_code") and cause.status_code in TRANSIENT_STATUS_CODES


async def plan_query(
    query: str,
    usage_sink: dict[str, object] | None = None,
) -> QueryPlan:
    """Plan a query with bounded retry on transient OpenAI errors."""
    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return await _call_planner_llm(query, usage_sink=usage_sink)
        except Exception as exc:
            last_exc = exc
            is_transient = _is_transient_openai_error(exc)

            if not is_transient or attempt >= MAX_RETRIES:
                logger.warning(
                    "planner_llm_failed",
                    attempt=attempt,
                    max_retries=MAX_RETRIES,
                    error=str(exc),
                    is_transient=is_transient,
                )
                break

            wait = 2**attempt  # exponential backoff: 2, 4, 8 seconds
            logger.warning(
                "planner_llm_retry",
                attempt=attempt,
                wait_seconds=wait,
                error=str(exc),
            )
            await asyncio.sleep(wait)

    # If the last failure was transient and we exhausted retries, surface 503
    if last_exc and _is_transient_openai_error(last_exc):
        raise PlannerTransientError(
            f"Planner failed after {MAX_RETRIES} attempts due to transient LLM error: {last_exc}"
        ) from last_exc

    # Deterministic fallback for non-transient failures
    logger.error(
        "planner_fallback",
        error=str(last_exc) if last_exc else "unknown",
        query=query,
    )
    return QueryPlan(
        query_type="single_lookup",
        requires_multi_agent=False,
        steps=[
            QueryPlanStep(
                index=0,
                action="retrieve",
                args={"query": query},
            )
        ],
        clarification_needed=None,
    )
