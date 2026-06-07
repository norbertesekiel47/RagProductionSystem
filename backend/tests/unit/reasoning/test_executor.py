from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from app.reasoning.executor import (
    ExecutionError,
    _build_dependency_order,
    _has_cycle,
    execute_plan,
)
from app.reasoning.planner import QueryPlan, QueryPlanStep
from app.reasoning.tools import TOOL_REGISTRY

# ---------------------------------------------------------------------------
# _has_cycle
# ---------------------------------------------------------------------------

def test_has_cycle_empty_steps():
    """Empty step list has no cycle."""
    assert _has_cycle([]) is False


def test_has_cycle_single_step_no_deps():
    """A single step with no dependencies has no cycle."""
    steps = [QueryPlanStep(index=0, action="retrieve", args={"query": "x"})]
    assert _has_cycle(steps) is False


def test_has_cycle_two_steps_linear():
    """Linear dependency chain has no cycle."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "x"}),
        QueryPlanStep(index=1, action="calc", args={"expression": "1+1"}, depends_on=[0]),
    ]
    assert _has_cycle(steps) is False


def test_has_cycle_simple_cycle():
    """A -> B -> A is a cycle."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "x"}, depends_on=[1]),
        QueryPlanStep(index=1, action="calc", args={"expression": "1+1"}, depends_on=[0]),
    ]
    assert _has_cycle(steps) is True


def test_has_cycle_self_loop():
    """A step depending on itself is a cycle."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "x"}, depends_on=[0]),
    ]
    assert _has_cycle(steps) is True


def test_has_cycle_three_node_cycle():
    """A -> B -> C -> A is a cycle."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "a"}, depends_on=[2]),
        QueryPlanStep(index=1, action="retrieve", args={"query": "b"}, depends_on=[0]),
        QueryPlanStep(index=2, action="calc", args={"expression": "1"}, depends_on=[1]),
    ]
    assert _has_cycle(steps) is True


def test_has_cycle_diamond_no_cycle():
    """Diamond shape: 0 -> 1, 0 -> 2, 1 -> 3, 2 -> 3 has no cycle."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
        QueryPlanStep(index=1, action="calc", args={"expression": "1"}, depends_on=[0]),
        QueryPlanStep(index=2, action="calc", args={"expression": "2"}, depends_on=[0]),
        QueryPlanStep(index=3, action="synthesize", args={"prompt": "final"}, depends_on=[1, 2]),
    ]
    assert _has_cycle(steps) is False


def test_has_cycle_missing_dependency():
    """A step depending on a non-existent step does not form a cycle."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "x"}),
        QueryPlanStep(index=1, action="calc", args={"expression": "1"}, depends_on=[99]),
    ]
    assert _has_cycle(steps) is False


def test_has_cycle_disconnected_components():
    """Disconnected components with no cycles."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
        QueryPlanStep(index=1, action="retrieve", args={"query": "b"}),
    ]
    assert _has_cycle(steps) is False


# ---------------------------------------------------------------------------
# _build_dependency_order
# ---------------------------------------------------------------------------

def test_build_dependency_order_empty():
    """Empty steps produce empty order."""
    assert _build_dependency_order([]) == []


def test_build_dependency_order_single_step():
    steps = [QueryPlanStep(index=0, action="retrieve", args={"query": "x"})]
    assert _build_dependency_order(steps) == [0]


def test_build_dependency_order_linear():
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "x"}),
        QueryPlanStep(index=1, action="calc", args={"expression": "1"}, depends_on=[0]),
        QueryPlanStep(index=2, action="synthesize", args={"prompt": "p"}, depends_on=[1]),
    ]
    order = _build_dependency_order(steps)
    assert order == [0, 1, 2]


def test_build_dependency_order_diamond():
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
        QueryPlanStep(index=1, action="calc", args={"expression": "1"}, depends_on=[0]),
        QueryPlanStep(index=2, action="calc", args={"expression": "2"}, depends_on=[0]),
        QueryPlanStep(index=3, action="synthesize", args={"prompt": "final"}, depends_on=[1, 2]),
    ]
    order = _build_dependency_order(steps)
    # 0 must come before 1 and 2; 1 and 2 must come before 3
    assert order.index(0) < order.index(1)
    assert order.index(0) < order.index(2)
    assert order.index(1) < order.index(3)
    assert order.index(2) < order.index(3)
    assert order[0] == 0


def test_build_dependency_order_multiple_roots():
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
        QueryPlanStep(index=1, action="retrieve", args={"query": "b"}),
        QueryPlanStep(index=2, action="synthesize", args={"prompt": "c"}, depends_on=[0, 1]),
    ]
    order = _build_dependency_order(steps)
    assert order.index(0) < order.index(2)
    assert order.index(1) < order.index(2)
    assert order[0] in {0, 1}
    assert order[1] in {0, 1}


def test_build_dependency_order_raises_on_cycle():
    """Cyclic dependencies should raise ExecutionError."""
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "a"}, depends_on=[1]),
        QueryPlanStep(index=1, action="calc", args={"expression": "1"}, depends_on=[0]),
    ]
    with pytest.raises(ExecutionError) as exc_info:
        _build_dependency_order(steps)
    assert "cycle" in str(exc_info.value).lower() or "resolve" in str(exc_info.value).lower()


def test_build_dependency_order_self_loop():
    steps = [
        QueryPlanStep(index=0, action="retrieve", args={"query": "x"}, depends_on=[0]),
    ]
    with pytest.raises(ExecutionError):
        _build_dependency_order(steps)


# ---------------------------------------------------------------------------
# execute_plan
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_registry(monkeypatch):
    """Temporarily replace TOOL_REGISTRY with deterministic mocks."""
    original = dict(TOOL_REGISTRY)
    mocks: dict[str, AsyncMock] = {}

    async def make_result(tool: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"tool": tool, "args": args, "status": "ok"}

    for key in original:
        m = AsyncMock(side_effect=lambda a, k=key: {"tool": k, "args": a, "status": "ok"})
        mocks[key] = m

    monkeypatch.setattr("app.reasoning.executor.TOOL_REGISTRY", mocks)
    return mocks


@pytest.mark.asyncio
async def test_execute_plan_empty():
    """Empty plan returns ok with empty outputs."""
    plan = QueryPlan(query_type="single_lookup", steps=[])
    result = await execute_plan(plan)
    assert result["status"] == "ok"
    assert result["step_outputs"] == {}
    assert result["error"] is None


@pytest.mark.asyncio
async def test_execute_plan_rejects_cyclic_plan(mock_registry):
    """execute_plan raises ExecutionError for cyclic plans."""
    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="calc", args={"expression": "1"}, depends_on=[1]),
            QueryPlanStep(index=1, action="calc", args={"expression": "2"}, depends_on=[0]),
        ],
    )
    with pytest.raises(ExecutionError) as exc_info:
        await execute_plan(plan)
    assert "circular" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_execute_plan_single_step(mock_registry):
    """Single-step plan executes the tool and records output."""
    plan = QueryPlan(
        query_type="single_lookup",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "hello"}),
        ],
    )
    result = await execute_plan(plan)
    assert result["status"] == "ok"
    assert 0 in result["step_outputs"]
    assert result["step_outputs"][0]["tool"] == "retrieve"
    assert result["step_outputs"][0]["args"]["query"] == "hello"
    assert mock_registry["retrieve"].called


@pytest.mark.asyncio
async def test_execute_plan_topological_order(mock_registry):
    """Multi-step plan executes in topological order."""
    call_order: list[int] = []

    async def tracking_tool(args: dict[str, Any]) -> dict[str, Any]:
        idx = args.get("index")
        if idx is not None:
            call_order.append(idx)
        return {"status": "ok"}

    mock_registry["retrieve"] = AsyncMock(side_effect=tracking_tool)
    mock_registry["calc"] = AsyncMock(side_effect=tracking_tool)

    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a", "index": 0}),
            QueryPlanStep(index=1, action="calc", args={"expression": "1", "index": 1}, depends_on=[0]),
        ],
    )
    result = await execute_plan(plan)
    assert result["status"] == "ok"
    assert call_order == [0, 1]


@pytest.mark.asyncio
async def test_execute_plan_step_output_passing(mock_registry):
    """Dependency outputs are injected into _dependency_outputs."""
    async def capture_tool(args: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "echo": args}

    mock_registry["retrieve"] = AsyncMock(side_effect=capture_tool)
    mock_registry["calc"] = AsyncMock(side_effect=capture_tool)

    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
            QueryPlanStep(index=1, action="calc", args={"expression": "1"}, depends_on=[0]),
            QueryPlanStep(index=2, action="calc", args={"expression": "2"}, depends_on=[0, 1]),
        ],
    )
    result = await execute_plan(plan)
    assert result["status"] == "ok"

    # Step 1 should receive step 0's output in _dependency_outputs
    step1_args = mock_registry["calc"].call_args_list[0][0][0]
    assert "_dependency_outputs" in step1_args
    assert len(step1_args["_dependency_outputs"]) == 1
    assert step1_args["_dependency_outputs"][0]["echo"]["query"] == "a"

    # Step 2 should receive outputs from steps 0 and 1
    step2_args = mock_registry["calc"].call_args_list[1][0][0]
    assert "_dependency_outputs" in step2_args
    assert len(step2_args["_dependency_outputs"]) == 2


@pytest.mark.asyncio
async def test_execute_plan_default_filters_injected(mock_registry):
    """Default filters are merged into retrieval actions."""
    captured_args: dict[str, Any] = {}

    async def capture_tool(args: dict[str, Any]) -> dict[str, Any]:
        captured_args.update(args)
        return {"status": "ok"}

    mock_registry["retrieve"] = AsyncMock(side_effect=capture_tool)

    plan = QueryPlan(
        query_type="single_lookup",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "q"}),
        ],
    )
    await execute_plan(plan, default_filters={"access_levels": [1, 2], "departments": ["eng"]})

    assert captured_args["filters"]["access_levels"] == [1, 2]
    assert captured_args["filters"]["departments"] == ["eng"]
    assert captured_args["query"] == "q"


@pytest.mark.asyncio
async def test_execute_plan_preserves_explicit_filters(mock_registry):
    """Explicit step filters override default filters, not replace them."""
    captured_args: dict[str, Any] = {}

    async def capture_tool(args: dict[str, Any]) -> dict[str, Any]:
        captured_args.update(args)
        return {"status": "ok"}

    mock_registry["retrieve"] = AsyncMock(side_effect=capture_tool)

    plan = QueryPlan(
        query_type="single_lookup",
        steps=[
            QueryPlanStep(
                index=0,
                action="retrieve",
                args={"query": "q", "filters": {"departments": ["sales"]}},
            ),
        ],
    )
    await execute_plan(plan, default_filters={"access_levels": [1], "departments": ["eng"]})

    # Default filters are merged; explicit step filter wins for departments
    assert captured_args["filters"]["access_levels"] == [1]
    assert captured_args["filters"]["departments"] == ["sales"]


@pytest.mark.asyncio
async def test_execute_plan_unknown_tool(mock_registry, monkeypatch):
    """Unknown tool action raises ExecutionError with step_index set."""
    # Temporarily remove all tools so every action is unknown
    monkeypatch.setattr("app.reasoning.executor.TOOL_REGISTRY", {})
    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "x"}),
        ],
    )
    with pytest.raises(ExecutionError) as exc_info:
        await execute_plan(plan)
    assert "unknown" in str(exc_info.value).lower()
    assert exc_info.value.step_index == 0


@pytest.mark.asyncio
async def test_execute_plan_tool_failure_propagates(mock_registry):
    """Tool execution failures propagate as ExecutionError."""
    async def fail_tool(args: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("tool broke")

    mock_registry["retrieve"] = AsyncMock(side_effect=fail_tool)

    plan = QueryPlan(
        query_type="single_lookup",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "x"}),
        ],
    )
    with pytest.raises(ExecutionError) as exc_info:
        await execute_plan(plan)
    assert "Step 0" in str(exc_info.value)
    assert "tool broke" in str(exc_info.value)
    assert exc_info.value.step_index == 0
