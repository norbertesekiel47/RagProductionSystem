"""The daily spending cap: it refuses before a call is made, and it keeps honest books."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import anyio
import psycopg
import pytest
from openai import OpenAIError

from app.llm.budget import BudgetSpentError, DailyBudget
from app.llm.model import ModelError, OpenAIModel
from tests.world import World, ask

Create = Callable[..., Awaitable[Any]]


def books(world: World) -> tuple[Decimal, Decimal]:
    """(spent, set aside) today."""
    found = world.sql("SELECT spent_usd, reserved_usd FROM spend")
    return found[0] if found else (Decimal(0), Decimal(0))


def openai_model(world: World, cap: str, create: Create) -> OpenAIModel:
    """The real client code, with the one network call replaced."""
    model = OpenAIModel(DailyBudget(world.database.pool, Decimal(cap)))
    model._client = SimpleNamespace(responses=SimpleNamespace(create=create))  # type: ignore[assignment]
    return model


async def replies(**request: Any) -> Any:
    details = SimpleNamespace(cached_tokens=0)
    used = SimpleNamespace(input_tokens=1_000, output_tokens=100, input_tokens_details=details)
    return SimpleNamespace(status="completed", usage=used, output=[], output_text="Hello.")


async def respond(model: OpenAIModel) -> None:
    await model.respond(model="gpt-6-luna", instructions="Be brief.", items=[{"role": "user", "content": "Hi"}])


async def test_a_call_costs_what_the_provider_reports(empty: World) -> None:
    await respond(openai_model(empty, "1", replies))
    # 1,000 tokens in at 0.10 and 100 out at 0.50 dollars per million.
    assert books(empty) == (Decimal("0.000150"), Decimal(0))


async def test_calls_that_race_cannot_reserve_more_than_the_cap_together(empty: World) -> None:
    budget = DailyBudget(empty.database.pool, Decimal("1.00"))
    decided, everyone_decided = 0, asyncio.Event()

    async def spend() -> bool:
        nonlocal decided
        admitted = False
        try:
            async with budget.reserve(Decimal("0.30")) as reservation:
                admitted, decided = True, decided + 1
                await everyone_decided.wait()  # hold the money while the others try
                reservation.settle(Decimal("0.10"))
        except BudgetSpentError:
            decided += 1
        return admitted

    waiting = "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    empty.sql("INSERT INTO spend (day) VALUES (current_date)")
    async with asyncio.timeout(20):
        with psycopg.connect(empty.url) as other:
            # Someone else holds today's row until four calls, all the pool allows, are waiting to change it.
            other.execute("SELECT 1 FROM spend FOR UPDATE")
            calls = [asyncio.create_task(spend()) for _ in range(20)]
            while empty.sql(waiting) != [(4,)]:  # noqa: ASYNC110 - the database sends no event for this
                await asyncio.sleep(0.01)
        while decided < 20:  # noqa: ASYNC110 - counting, not waiting for one thing
            await asyncio.sleep(0.01)
    held = books(empty)
    everyone_decided.set()  # before any check, so a failure leaves no half-finished call to disturb the next test
    assert sum(await asyncio.gather(*calls)) == 3
    assert held == (Decimal(0), Decimal("0.90"))
    assert books(empty) == (Decimal("0.30"), Decimal(0))


async def test_nothing_is_sent_once_the_budget_has_no_room(empty: World) -> None:
    sent, everyone_decided = 0, asyncio.Event()

    async def count(**request: Any) -> Any:
        nonlocal sent
        sent += 1
        await everyone_decided.wait()  # a call that ends early would make room for another
        return await replies()

    # One call could cost at most 0.003 dollars and a little, so 0.01 has room for three at a time.
    model = openai_model(empty, "0.01", count)
    calls = [asyncio.create_task(respond(model)) for _ in range(12)]
    async with asyncio.timeout(20):
        while sent + sum(call.done() for call in calls) < 12:  # noqa: ASYNC110 - counting, as above
            await asyncio.sleep(0.01)
    everyone_decided.set()
    results = await asyncio.gather(*calls, return_exceptions=True)
    refused = [result for result in results if isinstance(result, BudgetSpentError)]
    assert (sent, len(refused)) == (3, 9)


async def test_a_budget_of_nothing_refuses_the_first_call(empty: World) -> None:
    async def never(**request: Any) -> Any:
        raise AssertionError("a call was sent")

    with pytest.raises(BudgetSpentError):
        await respond(openai_model(empty, "0", never))


async def test_a_failed_call_releases_what_it_set_aside_and_is_counted_as_spent(empty: World) -> None:
    """The provider may have done the work before the connection broke, so the most it could cost is booked."""

    async def fails(**request: Any) -> Any:
        raise OpenAIError("connection reset")

    with pytest.raises(ModelError):
        await respond(openai_model(empty, "1", fails))
    spent, reserved = books(empty)
    assert reserved == 0
    assert Decimal("0.003") <= spent < Decimal("0.0031")  # 6,000 tokens out at 0.50 per million, and a little in


async def test_a_visitor_who_leaves_does_not_take_the_reservation_along(empty: World) -> None:
    """The web server cancels a request in a way that also cuts short any later wait in the same task."""
    sent = asyncio.Event()

    async def hangs(**request: Any) -> Any:
        sent.set()
        await asyncio.Event().wait()

    model = openai_model(empty, "1", hangs)
    async with anyio.create_task_group() as request:
        request.start_soon(respond, model)
        await sent.wait()
        request.cancel_scope.cancel()
    async with asyncio.timeout(5):
        while books(empty)[1] != 0:  # noqa: ASYNC110 - the row changes in the database, which sends no event
            await asyncio.sleep(0.02)


async def test_a_question_over_budget_is_told_so_and_leaves_no_run(empty: World) -> None:
    async with empty.client("new_hire", openai_model(empty, "0", replies)) as client:
        events = await ask(client, "How much leave do I get?")
        assert events[-1][0] == "error"
        assert events[-1][1]["message"].startswith("Today's demo budget is used up.")
        assert (await client.get("/api/runs")).json() == {"runs": []}


async def test_the_budget_shown_to_people_is_what_was_spent(empty: World) -> None:
    await respond(openai_model(empty, "1", replies))
    async with empty.client() as client:
        assert (await client.get("/api/session")).json()["budget"] == {"spent_usd": 0.00015, "cap_usd": 5.0}
