"""Saving a page: versions, repeats, and all or nothing."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

import psycopg
import pytest

from app.core import seed
from app.core.settings import settings
from app.ingest.store import (
    MAX_CHARS,
    DocumentError,
    NewDocument,
    chunk_id,
    prepare,
    remove,
    save,
)
from app.llm.vectors import Vector
from tests.fakes import WordEmbedder
from tests.pages import LEAVE_2024, LEAVE_2025, page
from tests.world import World


def periods(world: World, source: str = "leave") -> list[tuple[str, str | None]]:
    found = world.sql(
        "SELECT effective_from, effective_to FROM documents WHERE source = %s ORDER BY effective_from", [source]
    )
    return [(start.isoformat(), end.isoformat() if end else None) for start, end in found]


def everything(world: World) -> list[list[tuple[Any, ...]]]:
    return [
        world.sql("SELECT * FROM documents ORDER BY id"),
        world.sql("SELECT * FROM chunks ORDER BY id"),
        world.sql("SELECT * FROM chunk_terms ORDER BY lexeme, chunk_id"),
    ]


async def test_a_newer_version_closes_the_older_one(empty: World) -> None:
    await empty.add(LEAVE_2024)
    assert periods(empty) == [("2024-01-01", None)]
    await empty.add(LEAVE_2025)
    assert periods(empty) == [("2024-01-01", "2025-06-01"), ("2025-06-01", None)]
    assert empty.sql("SELECT DISTINCT document_id, effective_to FROM chunks ORDER BY 1") == [
        ("leave@2024-01-01", date(2025, 6, 1)),
        ("leave@2025-06-01", None),
    ]


async def test_versions_that_arrive_out_of_order_end_up_in_order(empty: World) -> None:
    middle = page("leave", "Every team member gets 22 days.", day="2024-09-01")
    await empty.add(LEAVE_2025, LEAVE_2024, middle)
    assert periods(empty) == [("2024-01-01", "2024-09-01"), ("2024-09-01", "2025-06-01"), ("2025-06-01", None)]


async def test_versions_saved_at_the_same_moment_still_leave_one_current(empty: World) -> None:
    versions = [page("leave", f"Version {n} of the rules.", day=f"2024-0{n}-01") for n in range(1, 9)]
    await asyncio.gather(*(empty.add(version) for version in versions))
    ends = [end for _, end in periods(empty)]
    assert ends == [f"2024-0{n}-01" for n in range(2, 9)] + [None]


async def test_the_same_page_twice_changes_nothing(empty: World) -> None:
    await empty.add(LEAVE_2025)
    before = everything(empty)
    await empty.add(LEAVE_2025)
    assert everything(empty) == before


async def test_a_corrected_page_with_the_same_date_replaces_its_passages(empty: World) -> None:
    await empty.add(LEAVE_2024, LEAVE_2025)
    await empty.add(page("leave", "Every team member gets 26 days.", day="2025-06-01"))
    assert periods(empty) == [("2024-01-01", "2025-06-01"), ("2025-06-01", None)]
    assert empty.sql("SELECT body FROM chunks WHERE effective_to IS NULL") == [("Every team member gets 26 days.",)]


async def test_a_page_moved_to_another_group_is_saved_even_when_its_text_is_the_same(empty: World) -> None:
    await empty.add(page("cards", "The limit is 500 euros."))
    await empty.add(page("cards", "The limit is 500 euros.", groups=("finance",)))
    assert empty.sql("SELECT groups FROM chunks") == [(["finance"],)]


async def test_a_corrected_title_is_saved(empty: World) -> None:
    await empty.add(page("cards", "The limit is 500 euros.", title="Compnay cards"))
    await empty.add(page("cards", "The limit is 500 euros.", title="Company cards"))
    assert empty.sql("SELECT title FROM documents") == [("Company cards",)]


class LastVectorIsWrong(WordEmbedder):
    async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
        vectors = await super().embed(texts)
        return [*vectors[:-1], vectors[-1][:3]]


async def test_a_failure_halfway_leaves_the_old_version_as_it_was(empty: World) -> None:
    await empty.add(LEAVE_2024)
    before = everything(empty)
    prepared = await prepare(LEAVE_2025, LastVectorIsWrong())
    assert len(prepared.passages) > 1, "the first passages go in before the last one fails"
    with pytest.raises(psycopg.DataError):
        async with empty.workers.connection() as connection, connection.transaction():
            await save(connection, prepared)
    assert everything(empty) == before


async def test_the_same_page_gets_the_same_ids_every_time(empty: World) -> None:
    await empty.add(LEAVE_2025)
    first = empty.sql("SELECT id FROM chunks ORDER BY ordinal")
    empty.sql("DELETE FROM documents")
    await empty.add(LEAVE_2025)
    assert empty.sql("SELECT id FROM chunks ORDER BY ordinal") == first


async def test_a_short_id_that_is_taken_becomes_a_longer_one(empty: World) -> None:
    """At 8 characters, two of 50,000 passages share an id about one time in four."""
    first = (await prepare(LEAVE_2025, empty.embedder)).passages[0]
    short = chunk_id(LEAVE_2025, 0, first)
    await empty.add(page("cards", "The limit is 500 euros."))
    empty.sql("DELETE FROM chunk_terms")
    empty.sql("UPDATE chunks SET id = %s", [short])
    await empty.add(LEAVE_2025)
    ids = [
        found
        for (found,) in empty.sql("SELECT id FROM chunks WHERE document_id = %s ORDER BY ordinal", [LEAVE_2025.id])
    ]
    assert ids[0] == chunk_id(LEAVE_2025, 0, first, length=32)
    assert [len(found) for found in ids[1:]] == [8] * (len(ids) - 1)
    assert empty.sql("SELECT count(*) FROM chunks WHERE id = %s", [short]) == [(1,)]


# ---------------------------------------------------------------- who may open an older version


@pytest.mark.parametrize(
    ("older", "newer", "expected"),
    [
        (["everyone"], ["everyone"], ["everyone"]),
        (["everyone"], ["security"], ["security"]),
        (["security"], ["everyone"], ["security"]),
        (["finance", "security"], ["security", "people"], ["security"]),
        (["support"], ["security"], ["admin"]),
        (["everyone"], ["admin"], ["admin"]),
    ],
)
async def test_an_older_version_is_open_to_no_more_people_than_the_next(
    empty: World, older: list[str], newer: list[str], expected: list[str]
) -> None:
    await empty.add(page("cards", "The limit is 500 euros."), page("cards", "It is 900 euros.", day="2026-01-01"))
    for day, groups in (("2025-01-01", older), ("2026-01-01", newer)):
        empty.sql("UPDATE documents SET groups = %s WHERE effective_from = %s", [groups, day])
    empty.sql("SELECT close_history('2026-01-01')")
    assert groups_by_day(empty) == {"2025-01-01": expected, "2026-01-01": newer}


def groups_by_day(world: World) -> dict[str, list[str]]:
    return {day.isoformat(): groups for day, groups in world.sql("SELECT effective_from, groups FROM documents")}


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
async def test_closing_a_page_closes_its_history_whatever_the_order(empty: World, order: tuple[int, ...]) -> None:
    versions = [
        page("cards", "The limit is 500 euros.", day="2024-01-01"),
        page("cards", "The limit is 900 euros.", day="2025-01-01", groups=("finance",)),
        page("cards", "The limit is 700 euros.", day="2026-01-01"),
    ]
    await empty.add(*(versions[n] for n in order))
    assert groups_by_day(empty) == {
        "2024-01-01": ["finance"], "2025-01-01": ["finance"], "2026-01-01": ["everyone"],
    }  # fmt: skip
    assert empty.sql("SELECT DISTINCT groups FROM chunk_terms ORDER BY 1") == [(["everyone"],), (["finance"],)]


async def test_a_version_that_has_not_started_closes_nothing_yet(empty: World) -> None:
    starts = date.today() + timedelta(days=3)
    await empty.add(
        page("cards", "The limit is 500 euros."),
        page("cards", "The limit is 900 euros.", day=starts.isoformat(), groups=("finance",)),
    )
    assert groups_by_day(empty) == {"2025-01-01": ["everyone"], starts.isoformat(): ["finance"]}
    assert empty.sql("SELECT close_history(%s)", [starts - timedelta(days=1)]) == [(0,)]
    assert empty.sql("SELECT close_history(%s)", [starts]) == [(1,)]
    assert empty.sql("SELECT close_history(%s)", [starts]) == [(0,)], "it was closed already"
    assert groups_by_day(empty)["2025-01-01"] == ["finance"]


# ---------------------------------------------------------------- removing


async def take_away(world: World, document_id: str) -> bool:
    async with world.workers.connection() as connection, connection.transaction():
        return bool((await remove(connection, document_id))["changed"])


async def test_removing_a_version_gives_its_days_to_the_one_before(empty: World) -> None:
    middle = page("leave", "Every team member gets 22 days.", day="2024-09-01")
    await empty.add(LEAVE_2024, middle, LEAVE_2025)
    assert await take_away(empty, middle.id)
    assert periods(empty) == [("2024-01-01", "2025-06-01"), ("2025-06-01", None)]
    assert await take_away(empty, LEAVE_2025.id)
    assert periods(empty) == [("2024-01-01", None)]
    assert empty.sql("SELECT DISTINCT document_id, effective_to FROM chunks") == [(LEAVE_2024.id, None)]


async def test_a_removed_page_leaves_nothing_behind(empty: World) -> None:
    await empty.add(LEAVE_2025)
    assert await take_away(empty, LEAVE_2025.id)
    assert everything(empty) == [[], [], []]
    assert not await take_away(empty, LEAVE_2025.id), "there is nothing left to remove"


async def test_removing_a_closed_version_does_not_open_the_one_before(empty: World) -> None:
    newer = page("cards", "The limit is 900 euros.", day="2026-01-01", groups=("finance",))
    await empty.add(page("cards", "The limit is 500 euros."), newer)
    assert await take_away(empty, newer.id)
    assert groups_by_day(empty) == {"2025-01-01": ["finance"]}


async def test_bundled_pages_are_loaded_once_and_do_not_come_back(
    empty: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "owner_database_url", empty.url)
    assert not seed.seeded()
    empty.sql("INSERT INTO loaded_corpora (sha256) VALUES (%s)", [seed._manifest_hash()])
    assert seed.seeded(), "with no page there at all, because the admin removed them"
    empty.sql("DELETE FROM loaded_corpora")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"source": "Has Spaces"}, "source name"),
        ({"source": "../etc/passwd"}, "source name"),
        ({"source": "x"}, "source name"),
        ({"title": "  "}, "title"),
        ({"title": "x" * 201}, "title"),
        ({"groups": ()}, "groups"),
        ({"groups": ("everyone", "wizards")}, "groups"),
        ({"body": " \n "}, "characters"),
        ({"body": "x" * (MAX_CHARS + 1)}, "characters"),
    ],
)
def test_a_page_that_cannot_be_stored_is_refused_up_front(changes: dict[str, Any], message: str) -> None:
    good: dict[str, Any] = {
        "source": "leave", "title": "Leave", "groups": ("everyone",), "effective_from": date(2025, 1, 1), "body": "x",
    }  # fmt: skip
    NewDocument(**good)
    with pytest.raises(DocumentError, match=message):
        NewDocument(**(good | changes))
