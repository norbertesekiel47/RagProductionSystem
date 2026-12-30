"""How often one caller may ask."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from app.core.limits import allow
from app.core.settings import settings
from tests.fakes import NOTHING_FOUND, ScriptedModel
from tests.world import World

DAY = 86_400
QUESTION = {"question": "How much leave do I get?"}


async def test_calls_over_the_limit_are_refused_even_when_they_come_at_once(empty: World) -> None:
    answers = await asyncio.gather(*(allow(empty.database, "noor", 5, DAY) for _ in range(20)))
    assert sum(answers) == 5


async def test_each_caller_and_each_window_has_its_own_count(empty: World) -> None:
    assert await allow(empty.database, "noor", 1, DAY)
    assert not await allow(empty.database, "noor", 1, DAY)
    assert await allow(empty.database, "sam", 1, DAY)
    assert await allow(empty.database, "noor", 1, DAY * 7)


async def test_the_count_starts_again_in_the_next_window(empty: World) -> None:
    assert await allow(empty.database, "noor", 1, 1)
    await asyncio.sleep(1.1)
    assert await allow(empty.database, "noor", 1, 1)


async def statuses(client: httpx.AsyncClient, times: int, **headers: str) -> list[int]:
    return [(await client.post("/api/ask", json=QUESTION, headers=headers)).status_code for _ in range(times)]


async def start_of_a_minute() -> None:
    """The minute limit counts whole minutes, so do not begin in the last seconds of one."""
    left = 60 - time.time() % 60
    if left < 4:
        await asyncio.sleep(left + 0.5)


async def test_the_minute_limit_answers_429_before_the_model_is_asked(
    empty: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "questions_per_minute", 2)
    await start_of_a_minute()
    model = ScriptedModel(NOTHING_FOUND)
    async with empty.client("new_hire", model) as client:
        assert await statuses(client, 2) == [200, 200]
        asked = len(model.decisions)
        refused = await client.post("/api/ask", json=QUESTION)
        assert refused.status_code == 429
        assert refused.json()["error"] == "2 questions a minute is the limit."
        assert 1 <= int(refused.headers["retry-after"]) <= 60
        assert len(model.decisions) == asked
    async with empty.client("support_engineer", model) as other:
        assert await statuses(other, 1) == [200]


async def test_the_day_limit_answers_429(empty: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "questions_per_minute", 1_000)
    monkeypatch.setattr(settings, "questions_per_day", 2)
    async with empty.client("new_hire", ScriptedModel(NOTHING_FOUND)) as client:
        assert await statuses(client, 3) == [200, 200, 429]
        assert "questions a day is the limit" in (await client.post("/api/ask", json=QUESTION)).json()["error"]


async def test_a_made_up_address_does_not_buy_a_fresh_limit(empty: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "questions_per_minute", 1_000)
    monkeypatch.setattr(settings, "questions_per_day", 1)
    async with empty.client("new_hire", ScriptedModel(NOTHING_FOUND)) as client:
        assert await statuses(client, 1) == [200]
        assert await statuses(client, 1, **{"X-Forwarded-For": "203.0.113.9"}) == [429]

        # Behind a trusted proxy only the last address counts: the proxy wrote that one.
        monkeypatch.setattr(settings, "trust_forwarded_for", True)
        assert await statuses(client, 1, **{"X-Forwarded-For": "198.51.100.1, 203.0.113.9"}) == [200]
        assert await statuses(client, 1, **{"X-Forwarded-For": "198.51.100.2, 203.0.113.9"}) == [429]
        assert await statuses(client, 1, **{"X-Forwarded-For": "198.51.100.1, 203.0.113.10"}) == [200]


async def test_addresses_are_not_stored_as_they_are(empty: World) -> None:
    async with empty.client("new_hire", ScriptedModel(NOTHING_FOUND)) as client:
        await statuses(client, 1)
    callers = [caller for (caller,) in empty.sql("SELECT caller FROM request_counts")]
    assert callers
    assert all("127.0.0.1" not in caller for caller in callers)
