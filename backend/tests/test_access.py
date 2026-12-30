"""The thing that must not break: nobody receives text from a page outside their groups, by any path.

What each person may read comes from corpus/manifest.json and the table in leaks.py, never from the app.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.api import results
from app.core.db import rows
from tests.leaks import GROUPS, RESTRICTED, allowed, forbidden, leaks, pages
from tests.read_paths import READ_PATHS, everything_else, targets
from tests.world import PEOPLE, World

pytestmark = pytest.mark.usefixtures("no_limits")


@pytest.mark.parametrize("person", RESTRICTED)
@pytest.mark.parametrize("path", READ_PATHS)
async def test_nobody_gets_text_from_a_page_outside_their_groups(corpus: World, path: str, person: str) -> None:
    returned = await READ_PATHS[path](corpus, person, targets(corpus, forbidden(person)))
    assert leaks(person, returned) == []


@pytest.mark.parametrize("path", READ_PATHS)
async def test_the_same_requests_do_return_those_pages_to_the_admin(corpus: World, path: str) -> None:
    """Without this, the test above could pass because a path returns nothing, or because the detector is blind."""
    returned = await READ_PATHS[path](corpus, "admin", targets(corpus, forbidden("new_hire")))
    assert leaks("new_hire", returned) != []


@pytest.mark.parametrize("person", GROUPS)
async def test_the_page_list_is_exactly_the_pages_of_their_groups(corpus: World, person: str) -> None:
    async with corpus.client(person) as client:
        listed = (await client.get("/api/documents")).json()["documents"]
    assert {page["id"] for page in listed} == allowed(person)


@pytest.mark.parametrize("person", GROUPS)
async def test_every_page_opens_or_is_not_there_and_never_says_which(corpus: World, person: str) -> None:
    async with corpus.client(person) as client:
        missing = await client.get("/api/documents/no-such-page@2026-01-01")
        assert missing.status_code == 404
        for page in pages().values():
            response = await client.get(f"/api/documents/{page.id}")
            if page.id in allowed(person):
                assert response.json()["body"] == page.body
            else:
                assert (response.status_code, response.json()) == (404, missing.json())


@pytest.mark.parametrize("person", GROUPS)
async def test_the_demo_people_have_the_groups_they_should(corpus: World, person: str) -> None:
    assert set(PEOPLE[person].groups) == GROUPS[person]
    async with corpus.client(person) as client:
        assert set((await client.get("/api/session")).json()["user"]["groups"]) == GROUPS[person]


@pytest.mark.parametrize("person", RESTRICTED)
async def test_other_routes_carry_no_closed_text(corpus: World, person: str) -> None:
    assert leaks(person, await everything_else(corpus, person, [])) == []


@pytest.mark.parametrize("table", ["documents", "chunks", "chunk_terms", "runs", "run_steps", "jobs"])
async def test_with_no_person_set_there_are_no_rows(corpus: World, table: str) -> None:
    async with corpus.database.anonymous() as connection:
        assert await rows(connection, f"SELECT * FROM {table} LIMIT 1") == []


async def test_an_unknown_person_sees_no_rows(corpus: World) -> None:
    async with corpus.database.anonymous() as connection:
        await connection.execute("SELECT set_config('app.user_id', 'nobody', true)")
        assert await rows(connection, "SELECT id FROM documents") == []


@pytest.mark.parametrize("person", RESTRICTED)
async def test_only_the_admin_reaches_jobs_uploads_and_graded_answers(
    corpus: World, person: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    closed = pages()[min(forbidden(person))].body
    (tmp_path / "questions.json").write_text(json.dumps([{"answer": closed}]))
    monkeypatch.setattr(results, "RESULTS", tmp_path)
    new_page: dict[str, Any] = {
        "title": "Mine", "source": "mine", "groups": ["everyone"], "effective_from": "2026-01-01", "body": "text",
    }  # fmt: skip
    async with corpus.client(person) as client:
        replies = [
            await client.get("/api/jobs"),
            await client.post("/api/documents", json=new_page),
            await client.delete(f"/api/documents/{min(allowed(person))}"),
            await client.get("/api/results/questions"),
        ]
    async with corpus.client("admin") as client:
        graded = (await client.get("/api/results/questions")).json()
    assert [reply.status_code for reply in replies] == [403, 403, 403, 403]
    assert leaks(person, [reply.json() for reply in replies]) == []
    assert leaks(person, graded) != []
    assert corpus.sql("SELECT count(*) FROM jobs") == [(0,)]


@pytest.mark.parametrize("person", GROUPS)
async def test_vector_search_still_fills_its_page_when_most_rows_are_hidden(corpus: World, person: str) -> None:
    """The index returns neighbours before the policy drops them, so a naive search would come back short."""
    for target in targets(corpus, forbidden("new_hire"))[:12]:
        found = await READ_PATHS["search_by_vector"](corpus, person, [target])
        assert len(found) == 6
