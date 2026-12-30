"""Saving a page: versions, repeats, and all or nothing."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import date
from typing import Any

import psycopg
import pytest

from app.ingest.store import MAX_CHARS, DocumentError, NewDocument, prepare, save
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
