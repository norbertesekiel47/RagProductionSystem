from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from app.reasoning.planner import (
    MAX_RETRIES,
    PlannerTransientError,
    QueryPlan,
    QueryPlanStep,
    plan_query,
)


class FakeTransientError(Exception):
    """Fake transient error with a status_code attribute."""

    def __init__(self, status_code: int, message: str = "transient") -> None:
        super().__init__(message)
        self.status_code = status_code


class FakeError(Exception):
    """Fake non-transient error."""

    pass


@pytest.fixture
def mock_call_planner(monkeypatch):
    """Replace _call_planner_llm with an AsyncMock."""
    mock = AsyncMock()
    monkeypatch.setattr("app.reasoning.planner._call_planner_llm", mock)
    return mock


@pytest.mark.asyncio
async def test_plan_query_success_on_first_attempt(mock_call_planner):
    """Successful planning should not retry."""
    expected = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "hello"})],
    )
    mock_call_planner.return_value = expected

    result = await plan_query("hello")

    assert result == expected
    assert mock_call_planner.call_count == 1


@pytest.mark.asyncio
async def test_plan_query_retries_on_transient_429(mock_call_planner):
    """Retry up to MAX_RETRIES on 429 transient errors."""
    expected = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "hello"})],
    )
    # Fail twice with 429, then succeed
    mock_call_planner.side_effect = [
        FakeTransientError(429),
        FakeTransientError(429),
        expected,
    ]

    result = await plan_query("hello")

    assert result == expected
    assert mock_call_planner.call_count == 3


@pytest.mark.asyncio
async def test_plan_query_retries_on_transient_503(mock_call_planner):
    """Retry on 503 transient errors."""
    expected = QueryPlan(
        query_type="multi_step",
        steps=[
            QueryPlanStep(index=0, action="retrieve", args={"query": "a"}),
            QueryPlanStep(index=1, action="synthesize", args={"prompt": "b"}, depends_on=[0]),
        ],
    )
    mock_call_planner.side_effect = [
        FakeTransientError(503),
        expected,
    ]

    result = await plan_query("hello")

    assert result == expected
    assert mock_call_planner.call_count == 2


@pytest.mark.asyncio
async def test_plan_query_raises_503_after_max_retries(mock_call_planner):
    """After MAX_RETRIES transient failures, raise PlannerTransientError (503)."""
    mock_call_planner.side_effect = [FakeTransientError(429)] * (MAX_RETRIES + 1)

    with pytest.raises(PlannerTransientError) as exc_info:
        await plan_query("what is the budget?")

    assert exc_info.value.status_code == 503
    assert "transient" in str(exc_info.value).lower()
    assert mock_call_planner.call_count == MAX_RETRIES


@pytest.mark.asyncio
async def test_plan_query_falls_back_on_non_transient_error(mock_call_planner):
    """Non-transient errors should not retry and should immediately fall back."""
    mock_call_planner.side_effect = FakeError("something bad")

    result = await plan_query("compute total")

    assert result.query_type == "single_lookup"
    assert len(result.steps) == 1
    assert result.steps[0].action == "retrieve"
    assert result.steps[0].args.get("query") == "compute total"
    assert mock_call_planner.call_count == 1


@pytest.mark.asyncio
async def test_plan_query_exponential_backoff_timing(mock_call_planner, monkeypatch):
    """Retry waits should follow exponential backoff."""
    expected = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "x"})],
    )
    mock_call_planner.side_effect = [
        FakeTransientError(429),
        FakeTransientError(429),
        expected,
    ]

    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    await plan_query("x")

    assert len(sleeps) == 2
    assert sleeps[0] == 2**1  # attempt 1 waits 2 seconds
    assert sleeps[1] == 2**2  # attempt 2 waits 4 seconds


@pytest.mark.asyncio
async def test_plan_query_transient_error_with_nested_cause(mock_call_planner):
    """Transient detection should look at nested exception causes."""
    expected = QueryPlan(
        query_type="single_lookup",
        steps=[QueryPlanStep(index=0, action="retrieve", args={"query": "y"})],
    )

    inner = FakeTransientError(503)
    outer = RuntimeError("wrapped")
    outer.__cause__ = inner

    mock_call_planner.side_effect = [outer, expected]

    result = await plan_query("y")

    assert result == expected
    assert mock_call_planner.call_count == 2
