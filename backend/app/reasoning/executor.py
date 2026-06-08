from __future__ import annotations

from typing import Any

import structlog

from app.reasoning.planner import QueryPlan, QueryPlanStep
from app.reasoning.tools import TOOL_REGISTRY

logger = structlog.get_logger(__name__)


class ExecutionError(Exception):
    """Raised when plan execution fails."""

    def __init__(self, message: str, step_index: int | None = None) -> None:
        super().__init__(message)
        self.step_index = step_index


def _has_cycle(steps: list[QueryPlanStep]) -> bool:
    """Detect circular dependencies using DFS."""
    graph: dict[int, list[int]] = {}
    for step in steps:
        graph[step.index] = step.depends_on or []

    visited: set[int] = set()
    rec_stack: set[int] = set()

    def dfs(node: int) -> bool:
        visited.add(node)
        rec_stack.add(node)
        for dep in graph.get(node, []):
            if dep not in visited:
                if dfs(dep):
                    return True
            elif dep in rec_stack:
                return True
        rec_stack.remove(node)
        return False

    return any(node not in visited and dfs(node) for node in graph)


def _build_dependency_order(steps: list[QueryPlanStep]) -> list[int]:
    """Topological sort of steps by index."""
    # Kahn's algorithm
    in_degree: dict[int, int] = {s.index: 0 for s in steps}
    adj: dict[int, list[int]] = {s.index: [] for s in steps}

    for step in steps:
        for dep in step.depends_on or []:
            adj[dep] = adj.get(dep, []) + [step.index]
            in_degree[step.index] = in_degree.get(step.index, 0) + 1

    queue = [idx for idx, deg in in_degree.items() if deg == 0]
    queue.sort()
    order: list[int] = []

    while queue:
        node = queue.pop(0)
        order.append(node)
        for neighbor in sorted(adj.get(node, [])):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)
                queue.sort()

    if len(order) != len(steps):
        raise ExecutionError("Could not resolve step dependencies (possible cycle).")

    return order


async def execute_plan(
    plan: QueryPlan,
    *,
    default_filters: dict[str, Any] | None = None,
    usage_sink: dict[str, object] | None = None,
) -> dict[str, Any]:
    """Execute a query plan by running tools in topological order.

    Returns a dict with:
        status: "ok" | "error" | "refused"
        step_outputs: dict mapping step_index -> tool output dict
        error: str | None
    """
    default_filters = default_filters or {}

    if _has_cycle(plan.steps):
        raise ExecutionError(
            "Plan contains circular dependencies and cannot be executed.",
        )

    if not plan.steps:
        return {
            "status": "ok",
            "step_outputs": {},
            "error": None,
        }

    try:
        order = _build_dependency_order(plan.steps)
    except ExecutionError as exc:
        return {
            "status": "error",
            "step_outputs": {},
            "error": str(exc),
        }

    step_map: dict[int, QueryPlanStep] = {s.index: s for s in plan.steps}
    outputs: dict[int, Any] = {}

    for idx in order:
        step = step_map[idx]
        tool_fn = TOOL_REGISTRY.get(step.action)
        if tool_fn is None:
            raise ExecutionError(f"Unknown tool action: {step.action}", step_index=idx)

        # Resolve dependencies: inject prior outputs into args when appropriate
        args: dict[str, Any] = dict(step.args) if step.args else {}
        if step.depends_on:
            # Merge outputs from prior steps into current args context
            dep_outputs = [outputs[di] for di in step.depends_on if di in outputs]
            if dep_outputs:
                args["_dependency_outputs"] = dep_outputs

        # Inject default filters for retrieval actions if not explicitly set
        if step.action in ("retrieve", "vector_retrieve", "bm25_retrieve", "hybrid_retrieve"):
            if "filters" not in args:
                args["filters"] = {}
            if isinstance(args["filters"], dict):
                merged_filters = dict(default_filters)
                merged_filters.update(args["filters"])
                args["filters"] = merged_filters
            # Pass through token-usage sink so embedding costs are tracked
            if usage_sink is not None:
                args["_usage_sink"] = usage_sink

        logger.info("executing_step", step_index=idx, action=step.action)
        try:
            output = await tool_fn(args)
        except Exception as exc:
            logger.error("step_execution_error", step_index=idx, action=step.action, error=str(exc))
            raise ExecutionError(f"Step {idx} ({step.action}) failed: {exc}", step_index=idx) from exc

        outputs[idx] = output

    return {
        "status": "ok",
        "step_outputs": outputs,
        "error": None,
    }
