from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from app.reasoning.executor import ExecutionError
from app.reasoning.planner import QueryPlan, QueryPlanStep
from app.reasoning.router import (
    RouteType,
    classify_route,
    execute_route,
)


@pytest.fixture
def mock_plan_query(monkeypatch):
    """Replace plan_query with an AsyncMock."""
    mock = AsyncMock()
    monkeypatch.setattr("app.reasoning.router.plan_query", mock)
    return mock


@pytest.fixture
def mock_execute_plan(monkeypatch):
    """Replace execute_plan with an AsyncMock."""
    mock = AsyncMock()
    monkeypatch.setattr("app.reasoning.router.execute_plan", mock)
    return mock


# ---------------------------------------------------------------------------
# classify_route
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_classify_route_clarification_needed(mock_plan_query):
    """CLARIFY when plan.clarification_needed is set, regardless of query_type."""
    plan = QueryPlan(
        query_type="single_lookup",
        clarification_needed="Please specify the document type.",
        steps=[],
    )
    mock_plan_query.return_value = plan

    route, returned_plan = await classify_route("vague question")

    assert route == RouteType.CLARIFY
    assert returned_plan is plan
    assert mock_plan_query.call_count == 1


@pytest.mark.asyncio
async def test_classify_route_cannot_answer(mock_plan_query):
    """CANNOT_ANSWER when plan.query_type is cannot_answer."""
    plan = QueryPlan(query_type="cannot_answer", steps=[])
    mock_plan_query.return_value = plan

    route, returned_plan = await classify_route("weather on mars")

    assert route == RouteType.CANNOT_ANSWER
    assert returned_plan is plan


@pytest.mark.asyncio
async def test_classify_route_multi_agent_routes_to_multi_agent(mock_plan_query):
    """multi_agent query type routes to MULTI_AGENT in M6."""
    plan = QueryPlan(
        query_type="multi_agent",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
            QueryPlanStep(index=1, action="retrieve", args={"query": "b"}),
        ],
    )
    mock_plan_query.return_value = plan

    route, _ = await classify_route("compare a and b")

    assert route == RouteType.MULTI_AGENT


@pytest.mark.asyncio
async def test_classify_route_multi_step_by_type(mock_plan_query):
    """MULTI_STEP when plan.query_type is multi_step."""
    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
            QueryPlanStep(index=1, action="synthesize", args={"prompt": "b"}, depends_on=[0]),
        ],
    )
    mock_plan_query.return_value = plan

    route, _ = await classify_route("complex question")

    assert route == RouteType.MULTI_STEP


@pytest.mark.asyncio
async def test_classify_route_multi_step_by_step_count(mock_plan_query):
    """MULTI_STEP when there are 2 or more steps, even if type is single_lookup."""
    plan = QueryPlan(
        query_type="single_lookup",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
            QueryPlanStep(index=1, action="retrieve", args={"query": "b"}),
        ],
    )
    mock_plan_query.return_value = plan

    route, _ = await classify_route("two lookups")

    assert route == RouteType.MULTI_STEP


@pytest.mark.asyncio
async def test_classify_route_single_lookup(mock_plan_query):
    """SINGLE_LOOKUP for simple single-step plans."""
    plan = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "x"})],
    )
    mock_plan_query.return_value = plan

    route, _ = await classify_route("simple question")

    assert route == RouteType.SINGLE_LOOKUP


@pytest.mark.asyncio
async def test_classify_route_single_lookup_no_steps(mock_plan_query):
    """SINGLE_LOOKUP even if steps are empty (executor will synthesize minimal plan)."""
    plan = QueryPlan(query_type="single_lookup", steps=[])
    mock_plan_query.return_value = plan

    route, _ = await classify_route("no steps")

    assert route == RouteType.SINGLE_LOOKUP


@pytest.mark.asyncio
async def test_classify_route_fast_path_skips_planner(mock_plan_query):
    """Fast path: simple factual questions skip the planner LLM call."""
    # "What is the refund policy?" matches the factual pattern and is >=4 words
    route, plan = await classify_route("What is the refund policy?")

    assert route == RouteType.SINGLE_LOOKUP
    assert plan.query_type == "single_lookup"
    assert len(plan.steps) == 1
    assert plan.steps[0].action == "retrieve"
    # Planner should NOT have been called
    assert mock_plan_query.call_count == 0


@pytest.mark.asyncio
async def test_classify_route_fast_path_short_queries_go_to_planner(mock_plan_query):
    """Fast path: short queries (<4 words) go through the planner for clarification."""
    plan = QueryPlan(
        query_type="clarify",
        clarification_needed="Which policy?",
        steps=[],
    )
    mock_plan_query.return_value = plan

    route, _ = await classify_route("the policy")

    assert route == RouteType.CLARIFY
    assert mock_plan_query.call_count == 1


# ---------------------------------------------------------------------------
# execute_route
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_execute_route_clarify(mock_plan_query):
    """CLARIFY route returns clarify status with no execution."""
    plan = QueryPlan(
        query_type="clarify",
        clarification_needed="Which department?",
        steps=[],
    )

    result = await execute_route("which budget?", RouteType.CLARIFY, plan)

    assert result["status"] == "clarify"
    assert result["route"] == RouteType.CLARIFY
    assert result["plan"] is plan
    assert result["error"] is None
    assert result["step_outputs"] == {}


@pytest.mark.asyncio
async def test_execute_route_cannot_answer(mock_plan_query):
    """CANNOT_ANSWER route returns refused status."""
    plan = QueryPlan(query_type="cannot_answer", steps=[])

    result = await execute_route("weather on mars", RouteType.CANNOT_ANSWER, plan)

    assert result["status"] == "refused"
    assert result["route"] == RouteType.CANNOT_ANSWER
    assert "cannot be answered" in result["error"]
    assert result["step_outputs"] == {}


@pytest.mark.asyncio
async def test_execute_route_single_lookup_success(mock_execute_plan):
    """SINGLE_LOOKUP delegates to execute_plan and returns ok."""
    mock_execute_plan.return_value = {
        "status": "ok",
        "step_outputs": {0: {"tool": "retrieve", "status": "ok"}},
        "error": None,
    }
    plan = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "q"})],
    )

    result = await execute_route("q", RouteType.SINGLE_LOOKUP, plan)

    assert result["status"] == "ok"
    assert result["route"] == RouteType.SINGLE_LOOKUP
    assert result["step_outputs"][0]["tool"] == "retrieve"
    assert mock_execute_plan.called


@pytest.mark.asyncio
async def test_execute_route_single_lookup_creates_step_if_empty(mock_execute_plan):
    """SINGLE_LOOKUP builds a minimal retrieve step if plan.steps is empty."""
    mock_execute_plan.return_value = {
        "status": "ok",
        "step_outputs": {0: {"tool": "retrieve", "status": "ok"}},
        "error": None,
    }
    plan = QueryPlan(query_type="single_lookup", steps=[])

    result = await execute_route("empty plan query", RouteType.SINGLE_LOOKUP, plan)

    assert len(plan.steps) == 1
    assert plan.steps[0].action == "retrieve"
    assert plan.steps[0].args.get("query") == "empty plan query"
    assert result["status"] == "ok"


@pytest.mark.asyncio
async def test_execute_route_single_lookup_execution_error(mock_execute_plan):
    """SINGLE_LOOKUP returns refused on ExecutionError."""
    mock_execute_plan.side_effect = ExecutionError("boom")
    plan = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "q"})],
    )

    result = await execute_route("q", RouteType.SINGLE_LOOKUP, plan)

    assert result["status"] == "refused"
    assert "boom" in result["error"]
    assert result["step_outputs"] == {}


@pytest.mark.asyncio
async def test_execute_route_multi_step_success(mock_execute_plan):
    """MULTI_STEP delegates to execute_plan and returns ok."""
    mock_execute_plan.return_value = {
        "status": "ok",
        "step_outputs": {
            0: {"tool": "retrieve", "status": "ok"},
            1: {"tool": "calc", "status": "ok"},
        },
        "error": None,
    }
    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
            QueryPlanStep(index=1, action="calc", args={"expression": "1+1"}, depends_on=[0]),
        ],
    )

    result = await execute_route("complex", RouteType.MULTI_STEP, plan)

    assert result["status"] == "ok"
    assert result["route"] == RouteType.MULTI_STEP
    assert len(result["step_outputs"]) == 2
    assert result["error"] is None


@pytest.mark.asyncio
async def test_execute_route_multi_step_execution_error(mock_execute_plan):
    """MULTI_STEP returns refused on ExecutionError."""
    mock_execute_plan.side_effect = ExecutionError("cycle detected")
    plan = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="calc", args={"expression": "1"}, depends_on=[1]),
            QueryPlanStep(index=1, action="calc", args={"expression": "2"}, depends_on=[0]),
        ],
    )

    result = await execute_route("complex", RouteType.MULTI_STEP, plan)

    assert result["status"] == "refused"
    assert "cycle detected" in result["error"]
    assert result["step_outputs"] == {}


@pytest.mark.asyncio
async def test_execute_route_multi_agent_success(mock_execute_plan):
    """MULTI_AGENT delegates to execute_plan and returns ok."""
    mock_execute_plan.return_value = {
        "status": "ok",
        "step_outputs": {0: {"tool": "retrieve", "status": "ok"}},
        "error": None,
    }
    plan = QueryPlan(
        query_type="multi_agent",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "a"})],
    )

    result = await execute_route("compare", RouteType.MULTI_AGENT, plan)

    assert result["status"] == "answered"
    assert result["route"] == RouteType.MULTI_AGENT


@pytest.mark.asyncio
async def test_execute_route_default_filters_passed(mock_execute_plan):
    """default_filters are forwarded to execute_plan."""
    mock_execute_plan.return_value = {"status": "ok", "step_outputs": {}, "error": None}
    plan = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "q"})],
    )
    filters = {"access_levels": [1, 2]}

    await execute_route("q", RouteType.SINGLE_LOOKUP, plan, default_filters=filters)

    _, kwargs = mock_execute_plan.call_args
    assert kwargs.get("default_filters") == filters


@pytest.mark.asyncio
async def test_execute_route_unhandled_route():
    """Unhandled route falls back to refused."""
    # Create a fake route type not in the normal enum
    class FakeRoute:
        value = "fake_route"

    plan = QueryPlan(query_type="single_lookup", steps=[])
    result = await execute_route("q", FakeRoute(), plan)  # type: ignore[arg-type]

    assert result["status"] == "refused"
    assert "Unhandled route" in result["error"]
