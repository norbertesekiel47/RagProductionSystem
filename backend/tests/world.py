"""One test database with the app's own objects on top of it, and a client that talks to the real API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx
import psycopg

from app.core.db import Database, Pool, make_pool
from app.core.settings import settings
from app.core.users import DEMO_USERS, User
from app.ingest.store import NewDocument, prepare, save
from app.llm.budget import DailyBudget
from app.llm.model import Model
from app.llm.vectors import Embedder
from app.main import app
from app.services import Services
from tests.databases import as_role

PEOPLE: dict[str, User] = {user.id: user for user in DEMO_USERS}


@dataclass
class World:
    url: str
    owner: psycopg.Connection
    database: Database
    workers: Pool
    embedder: Embedder

    def sql(self, statement: str, params: Sequence[Any] | None = None) -> list[tuple[Any, ...]]:
        """Run as the owner, whom no policy binds. For arranging a test and for checking what is really there."""
        cursor = self.owner.execute(statement.encode(), params)
        return cursor.fetchall() if cursor.description else []

    async def add(self, *documents: NewDocument) -> None:
        for document in documents:
            prepared = await prepare(document, self.embedder)
            async with self.workers.connection() as connection, connection.transaction():
                await save(connection, prepared)

    def services(self, model: Model | None = None, cap: str = "5") -> Services:
        return Services(self.database, DailyBudget(self.database.pool, Decimal(cap)), model, self.embedder)

    @asynccontextmanager
    async def client(self, person: str | None = None, model: Model | None = None) -> AsyncIterator[httpx.AsyncClient]:
        """The API on this database, signed in through its own sign-in route. One set of services at a time."""
        app.state.services = self.services(model)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://handbook") as client:
            if person is not None:
                (await client.post("/api/session", json={"user_id": person})).raise_for_status()
            yield client


@asynccontextmanager
async def open_world(url: str, embedder: Embedder, size: int = 4) -> AsyncIterator[World]:
    app_url = as_role(url, "rag_app", settings.app_role_password.get_secret_value())
    worker_url = as_role(url, "rag_worker", settings.worker_role_password.get_secret_value())
    database = Database(app_url)
    database.pool = make_pool(app_url, size)  # small, because every test process opens its own
    workers = make_pool(worker_url, size)
    await database.open()
    await workers.open(wait=True)
    try:
        with psycopg.connect(url, autocommit=True) as owner:
            yield World(url, owner, database, workers, embedder)
    finally:
        await workers.close()
        await database.close()


def events_in(stream: str) -> list[tuple[str, dict[str, Any]]]:
    """Server-sent events as (name, data) pairs."""
    events = []
    for block in stream.split("\n\n"):
        if block:
            name, data = block.split("\n")
            events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


async def ask(client: httpx.AsyncClient, question: str, mode: str = "agent") -> list[tuple[str, dict[str, Any]]]:
    response = await client.post("/api/ask", json={"question": question, "mode": mode})
    assert response.status_code == 200, response.text
    return events_in(response.text)
