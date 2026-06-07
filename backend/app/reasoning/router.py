from __future__ import annotations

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


async def classify_route(query: str) -> tuple[RouteType, QueryPlan]:
    """Plan the query and classify the execution route."""
    plan = await plan_query(query)

    if plan.clarification_needed:
        return RouteType.CLARIFY, plan

    if plan.query_type == "cannot_answer":
        return RouteType.CANNOT_ANSWER, plan

    if plan.query_type == "multi_agent":
        # M6 will implement full multi-agent handoff; for M5 fall back to multi_step
        return RouteType.MULTI_STEP, plan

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

    if route in (RouteType.MULTI_STEP, RouteType.MULTI_AGENT):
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
