"""Access under load, and access that is taken away after somebody has already read something."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import date, timedelta

import psycopg
import pytest

from app.agent.tools import Toolbox
from app.core.db import Database, make_pool, rows
from app.core.settings import settings
from app.ingest.store import remove
from app.retrieval.search import search
from tests.databases import as_role
from tests.fakes import ScriptedModel, cites, searches
from tests.leaks import GROUPS, allowed, forbidden
from tests.pages import page
from tests.read_paths import some, targets
from tests.world import PEOPLE, World, ask


@pytest.fixture
async def two_connections(corpus: World) -> AsyncIterator[Database]:
    """The corpus through a pool of two, so every connection is used by many people in turn."""
    url = as_role(corpus.url, "rag_app", settings.app_role_password.get_secret_value())
    database = Database(url)
    database.pool = make_pool(url, 2)
    await database.open()
    yield database
    await database.close()


async def test_people_searching_at_once_through_two_connections_never_see_each_others_pages(
    corpus: World, two_connections: Database
) -> None:
    wanted = some(targets(corpus, forbidden("new_hire")), 2)
    seen: dict[str, set[str]] = {person: set() for person in GROUPS}

    async def look(person: str) -> None:
        for target in wanted:
            vector = (await corpus.embedder.embed([target.query]))[0]
            async with two_connections.reading_as(PEOPLE[person]) as connection:
                hits = await search(connection, target.query, vector)
                await asyncio.sleep(0)
                listed = await rows(connection, "SELECT id FROM documents")
            seen[person] |= {hit.document_id for hit in hits} | {row["id"] for row in listed}

    async def look_as_nobody() -> None:
        for _ in range(20):
            async with two_connections.anonymous() as connection:
                assert await rows(connection, "SELECT id FROM documents") == []

    await asyncio.gather(*(look(person) for person in GROUPS), *(look_as_nobody() for _ in range(3)))
    assert seen == {person: allowed(person) for person in GROUPS}


async def test_a_request_that_is_cut_off_leaves_no_identity_on_its_connection(two_connections: Database) -> None:
    async def read_for_ever() -> None:
        async with two_connections.reading_as(PEOPLE["admin"]) as connection:
            await rows(connection, "SELECT id FROM documents, pg_sleep(30)")

    readers = [asyncio.create_task(read_for_ever()) for _ in range(2)]
    await asyncio.sleep(0.2)
    for reader in readers:
        reader.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reader
    for _ in range(4):
        async with two_connections.anonymous() as connection:
            assert await rows(connection, "SELECT id FROM documents") == []


SALARY = "The salary band for a senior engineer runs from 95,000 to 130,000 euros."


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE documents SET groups = '{finance}' WHERE source = 'salaries'",
        "UPDATE users SET groups = '{everyone}' WHERE id = 'people_partner'",
        "DELETE FROM documents WHERE source = 'salaries'",
    ],
    ids=["the page moves to another group", "the person leaves the group", "the page is deleted"],
)
async def test_an_old_run_disappears_when_its_page_is_closed_to_the_person(small: World, change: str) -> None:
    model = ScriptedModel(searches("senior engineer salary band"), cites("It is 95,000 to 130,000 euros.", SALARY))
    async with small.client("people_partner", model) as client:
        name, answer = (await ask(client, "What does a senior engineer earn?"))[-1]
        assert (name, answer["status"]) == ("answer", "verified")
        run = f"/api/runs/{answer['run_id']}"
        assert "130,000" in (await client.get(run)).text
        assert len((await client.get("/api/runs")).json()["runs"]) == 1

        small.sql(change)

        # The same cookie as before: nothing waits for a new sign-in.
        gone = await client.get(run)
        never = await client.get("/api/runs/00000000-0000-0000-0000-000000000000")
        assert (gone.status_code, gone.json()) == (404, never.json())
        assert (await client.get("/api/runs")).json() == {"runs": []}
        assert (await client.get("/api/documents/salaries@2025-01-01")).status_code == 404


async def test_a_newer_version_for_fewer_people_closes_the_old_one_on_every_way_to_read_it(small: World) -> None:
    question = "What does the visitor desk say?"
    model = ScriptedModel(
        searches("visitors front desk"), cites("Sign in at the desk.", "Visitors sign in at the front desk.")
    )
    async with small.client("new_hire", model) as client:
        run = (await ask(client, question))[-1][1]["run_id"]
        assert (await client.get(f"/api/runs/{run}")).status_code == 200
        await small.add(page("visitors", "Visitors now sign in at gate 7.", day="2026-01-01", groups=("engineering",)))
        for path in ("/api/documents/visitors@2025-01-01", "/api/documents/visitors@2026-01-01", f"/api/runs/{run}"):
            assert (await client.get(path)).status_code == 404
        assert "visitors" not in (await client.get("/api/documents")).text
    for person, sees in {"new_hire": False, "infra_engineer": True, "admin": True}.items():
        toolbox = Toolbox(PEOPLE[person], small.database, small.embedder)
        found = await toolbox.search("visitors front desk", as_of="2025-03-01")
        assert any(hit.document_id == "visitors@2025-01-01" for hit in found.hits) == sees


async def test_when_nobody_may_open_both_versions_only_the_admin_keeps_the_old_one(small: World) -> None:
    await small.add(page("salaries", "Bands are in the finance tool.", day="2026-01-01", groups=("finance",)))
    seen = {}
    for person in GROUPS:
        async with small.client(person) as client:
            seen[person] = (await client.get("/api/documents/salaries@2025-01-01")).status_code
    assert seen == {person: 200 if person == "admin" else 404 for person in GROUPS}


class Tomorrow(date):  # stands in for `date` in the module that asks what day it is
    @classmethod
    def today(cls) -> date:
        return date.today() + timedelta(days=1)


async def test_a_version_added_ahead_closes_the_old_one_on_its_day_with_no_worker(
    small: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    starts = Tomorrow.today().isoformat()
    await small.add(page("visitors", "Visitors now sign in at gate 7.", day=starts, groups=("engineering",)))
    path = "/api/documents/visitors@2025-01-01"
    async with small.client("new_hire") as client:
        assert (await client.get(path)).status_code == 200, "today it is still the rule"
        monkeypatch.setattr("app.core.db.date", Tomorrow)
        assert (await client.get(path)).status_code == 404
    monkeypatch.undo()
    small.database._history_closed_on = None


async def test_nothing_is_read_on_a_new_day_until_the_old_versions_are_closed(small: World) -> None:
    small.database._history_closed_on = None
    small.sql("ALTER FUNCTION close_history(date, text) RENAME TO away")
    try:
        with pytest.raises(psycopg.errors.UndefinedFunction):
            async with small.database.reading_as(PEOPLE["new_hire"]):
                pytest.fail("it was read all the same")
    finally:
        small.sql("ALTER FUNCTION away(date, text) RENAME TO close_history")
    async with small.database.reading_as(PEOPLE["new_hire"]) as connection:
        assert await rows(connection, "SELECT id FROM documents")


async def test_removing_a_page_removes_every_run_that_read_it(small: World) -> None:
    model = ScriptedModel(searches("senior engineer salary band"), cites("It is 95,000 to 130,000 euros.", SALARY))
    async with small.client("people_partner", model) as client:
        await ask(client, "What does a senior engineer earn?")
    small.sql(
        "INSERT INTO runs (id, user_id, question, mode, model, status, recorded) VALUES (gen_random_uuid(), "
        "'new_hire', 'Something else', 'agent', 'none', 'not_found', false)"
    )
    async with small.workers.connection() as connection, connection.transaction():
        await remove(connection, "salaries@2025-01-01")
    assert small.sql("SELECT question FROM runs") == [("Something else",)]
    assert small.sql("SELECT count(*) FROM run_steps") == [(0,)]


async def test_an_access_change_reaches_every_derived_row_at_once(small: World) -> None:
    small.sql("UPDATE documents SET groups = '{finance}' WHERE source = 'salaries'")
    copies = small.sql(
        """SELECT DISTINCT c.groups, t.groups FROM chunks c JOIN chunk_terms t ON t.chunk_id = c.id
            WHERE c.document_id = 'salaries@2025-01-01'"""
    )
    assert copies == [(["finance"], ["finance"])]


async def test_a_passage_takes_its_groups_from_its_page_whatever_the_writer_says(small: World) -> None:
    async with small.workers.connection() as connection:
        await connection.execute(
            """INSERT INTO chunks (id, document_id, ordinal, kind, heading, body, start_char, end_char, n_terms,
                                   groups, effective_from)
               VALUES ('sneaky', 'salaries@2025-01-01', 99, 'text', '', 'x', 0, 1, 1, '{everyone}', '1999-01-01')"""
        )
    assert small.sql("SELECT groups FROM chunks WHERE id = 'sneaky'") == [(["people"],)]


async def test_a_run_belongs_to_the_person_who_asked_and_to_the_admin(small: World) -> None:
    model = ScriptedModel(searches("annual leave"), cites("You get 25 days.", "25 days of paid annual leave"))
    async with small.client("new_hire", model) as client:
        run = (await ask(client, "How much leave do I get?"))[-1][1]["run_id"]
    statuses = {}
    for person in GROUPS:
        async with small.client(person) as client:
            statuses[person] = (await client.get(f"/api/runs/{run}")).status_code
            listed = [entry["id"] for entry in (await client.get("/api/runs")).json()["runs"]]
            assert (run in listed) == (statuses[person] == 200)
    assert statuses == {person: 200 if person in ("new_hire", "admin") else 404 for person in GROUPS}
