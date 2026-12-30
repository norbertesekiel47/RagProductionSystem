from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncIterator

import psycopg
import pytest

from app.core.bootstrap import add_users
from app.core.settings import settings
from tests import databases, pages
from tests.fakes import CorpusEmbedder, WordEmbedder
from tests.world import World, open_world


@pytest.hookimpl(optionalhook=True)  # so the suite also runs without xdist
def pytest_xdist_auto_num_workers() -> int:
    """For `-n auto`. Each process holds about ten connections, and the server allows 100 to everyone together."""
    return min(os.cpu_count() or 1, 6)


@pytest.fixture(scope="session")
async def small_database() -> AsyncIterator[World]:
    with databases.copy_of(databases.EMPTY, "small") as url:
        assert url == settings.owner_database_url, "code that reads the settings must reach this database too"
        async with open_world(url, WordEmbedder()) as world:
            yield world


def _clear(world: World) -> None:
    for table in ("runs", "documents", "jobs", "spend", "request_counts"):
        world.sql(f"DELETE FROM {table}")


@pytest.fixture
async def empty(small_database: World) -> World:
    """No pages, no runs, no jobs, nothing spent. The seven demo people are there."""
    # In a thread: a run that the last test left early may still be closing its books in this event loop, and holds
    # the row until it has. Waiting for that row on the loop itself would wait for ever.
    await asyncio.to_thread(_clear, small_database)
    add_users()
    return small_database


@pytest.fixture
async def small(empty: World) -> World:
    """The six short pages from pages.py."""
    await empty.add(*pages.ALL)
    return empty


@pytest.fixture(scope="session")
async def corpus() -> AsyncIterator[World]:
    """The whole handbook. Tests that use it must not change its pages."""
    with databases.copy_of(databases.CORPUS, "full") as url:
        async with open_world(url, CorpusEmbedder()) as world:
            yield world


@pytest.fixture
def no_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """For tests that ask many questions and are not about the limits."""
    monkeypatch.setattr(settings, "questions_per_minute", 100_000)
    monkeypatch.setattr(settings, "questions_per_day", 100_000)


def pytest_sessionfinish(session: pytest.Session) -> None:
    """The process that started the run drops the templates. By now every other process has ended."""
    if "PYTEST_XDIST_WORKER" not in os.environ:
        with contextlib.suppress(psycopg.OperationalError):  # no server, so nothing was made
            databases.drop_all_of_this_run()
