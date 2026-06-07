from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from app.reasoning.executor import ExecutionError, execute_plan
from app.reasoning.planner import QueryPlan, QueryPlanStep, plan_query


class RouteType(StrEnum):
    SINGLE_LOOKUP = "single_lookup"
    MULTI_STEP = "multi_step"
    MULTI_AGENT = "multi_agent"
    CLARIFY = "clarify"
    CANNOT_ANSWER = "cannot_answer"


# Patterns that suggest the query needs multi-step planning or clarification
_MULTI_STEP_INDICATORS = re.compile(
    r"(?:compare|versus|vs\.|difference between|and also|summarize.*and|"
    r"calculate|compute|how many.*total|list.*and|"
    r"what about|according to.*and|"
    r"(?:total|combined|sum of|add up|added together).*(?:week|day|month|year|dollar|cost|price|rate)|"
    r"(?:week|day|month|year|dollar|cost|price|rate).*(?:total|combined|sum of|add up|added together))",
    re.IGNORECASE,
)


def _looks_like_simple_lookup(query: str) -> bool:
    """Heuristic: does this query look like a simple factual lookup?

    If so, we skip the planner LLM call and use a deterministic single-step
    plan, saving 1-10+ seconds of latency for the common case.

    Conservative: only triggers for short, specific factual questions that
    mention a concrete topic. Vague, ambiguous, or multi-step queries
    always go through the planner.
    """
    q = query.strip()
    # Long queries likely need planning
    if len(q.split()) > 25:
        return False
    # Multi-step keywords need the planner
    if _MULTI_STEP_INDICATORS.search(q):
        return False
    # Very short or vague queries (<4 words) need the planner for clarification
    if len(q.split()) < 4:
        return False
    # Vague single-noun queries (e.g., "What is the policy?") need the planner
    # to detect ambiguity and produce a clarification.  A simple factual lookup
    # must mention a *specific* topic beyond generic nouns like "policy",
    # "rule", "document", or "procedure".
    _vague_noun_pattern = re.compile(
        r"\b(?:the policy|the rule|the document|the procedure|the guideline)\b",
        re.IGNORECASE,
    )
    if _vague_noun_pattern.search(q) and len(q.split()) <= 6:
        return False
    # Queries that look like factual questions with specific content indicators
    # (contain "what is", "how", "when", etc. AND a specific topic noun)
    factual_pattern = re.compile(
        r"^(?:what(?:'s| is)|how (?:do|does|many|much|long|far)"
        r"|when (?:is|does|was|did)"
        r"|where (?:is|does|can)"
        r"|tell me about|explain)\b",
        re.IGNORECASE,
    )
    return bool(factual_pattern.search(q))


async def classify_route(query: str) -> tuple[RouteType, QueryPlan]:
    """Plan the query and classify the execution route.

    Uses a fast deterministic path for simple factual queries
    to avoid the planner LLM latency overhead.
    """
    # Fast path: simple factual queries skip the planner LLM call entirely
    if _looks_like_simple_lookup(query):
        plan = QueryPlan(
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
        return RouteType.SINGLE_LOOKUP, plan

    # Complex queries: use the LLM planner
    plan = await plan_query(query)

    if plan.clarification_needed:
        return RouteType.CLARIFY, plan

    if plan.query_type == "cannot_answer":
        return RouteType.CANNOT_ANSWER, plan

    if plan.query_type == "multi_agent":
        return RouteType.MULTI_AGENT, plan

    if plan.query_type == "multi_step" or len(plan.steps) >= 2:
        return RouteType.MULTI_STEP, plan

    # Default: single lookup
    return RouteType.SINGLE_LOOKUP, plan


async def execute_route(
    query: str,
    route: RouteType,
    plan: QueryPlan,
    *,
    default_filters: dict[str, Any] | None = None,
    query_log_id: str | None = None,
) -> dict[str, Any]:
    """Execute the classified route.

    Returns a dict with:
        status: "ok" | "error" | "refused"
        route: RouteType
        plan: QueryPlan
        step_outputs: dict (for multi_step)
        error: str | None
    """
    if route == RouteType.CLARIFY:
        return {
            "status": "clarify",
            "route": route,
            "plan": plan,
            "step_outputs": {},
            "error": None,
        }

    if route == RouteType.CANNOT_ANSWER:
        return {
            "status": "refused",
            "route": route,
            "plan": plan,
            "step_outputs": {},
            "error": "The query cannot be answered from available documents.",
        }

    if route == RouteType.SINGLE_LOOKUP:
        # For single lookup, we build a minimal 1-step plan if needed
        if not plan.steps:
            plan.steps = [
                QueryPlanStep(
                    index=0,
                    action="retrieve",
                    args={"query": query},
                )
            ]
        try:
            result = await execute_plan(plan, default_filters=default_filters)
            return {
                "status": result["status"],
                "route": route,
                "plan": plan,
                "step_outputs": result.get("step_outputs", {}),
                "error": result.get("error"),
            }
        except ExecutionError as exc:
            return {
                "status": "refused",
                "route": route,
                "plan": plan,
                "step_outputs": {},
                "error": str(exc),
            }

    if route == RouteType.MULTI_AGENT:
        from app.agents.graph import run_multi_agent

        try:
            result = await run_multi_agent(
                query=query,
                query_log_id=query_log_id or "",
                plan=plan.model_dump() if hasattr(plan, "model_dump") else {},
                default_filters=default_filters,
            )
            return {
                "status": result["status"],
                "route": route,
                "plan": plan,
                "step_outputs": {},
                "error": result.get("error"),
                "final_answer": result.get("final_answer"),
                "citations": result.get("citations", []),
            }
        except Exception as exc:
            return {
                "status": "refused",
                "route": route,
                "plan": plan,
                "step_outputs": {},
                "error": str(exc),
            }

    if route == RouteType.MULTI_STEP:
        try:
            result = await execute_plan(plan, default_filters=default_filters)
            return {
                "status": result["status"],
                "route": route,
                "plan": plan,
                "step_outputs": result.get("step_outputs", {}),
                "error": result.get("error"),
            }
        except ExecutionError as exc:
            return {
                "status": "refused",
                "route": route,
                "plan": plan,
                "step_outputs": {},
                "error": str(exc),
            }

    # Fallback
    return {
        "status": "refused",
        "route": route,
        "plan": plan,
        "step_outputs": {},
        "error": f"Unhandled route: {route}",
    }
