"""Connections. The only way to read document text for a person is `reading_as(user)`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.settings import settings
from app.core.users import User

Connection = AsyncConnection[DictRow]
Pool = AsyncConnectionPool[Connection]


# Plan each query for its own values. After a few runs Postgres would otherwise switch to one plan for all
# of them, and for keyword search that plan is ten times slower.
OPTIONS = {"row_factory": dict_row, "options": "-c plan_cache_mode=force_custom_plan"}


def make_pool(url: str, size: int = 10) -> Pool:
    return AsyncConnectionPool(
        url, min_size=1, max_size=size, open=False, kwargs=OPTIONS, connection_class=AsyncConnection
    )


class Database:
    """The app's pool, connected as a role that row-level security binds."""

    def __init__(self, url: str) -> None:
        self.pool = make_pool(url)
        self._history_closed_on: date | None = None

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=20)
        await self.refuse_unsafe_role()

    async def close(self) -> None:
        await self.pool.close()

    async def refuse_unsafe_role(self) -> None:
        """Stop at startup if this role could walk past the policies: superuser, BYPASSRLS, or a table owner.
        A member of the owning role counts too, because Postgres does not apply policies to it either."""
        async with self.pool.connection() as connection:
            row = await one(
                connection,
                """SELECT r.rolsuper OR r.rolbypassrls AS bypasses,
                          EXISTS (SELECT 1 FROM pg_class c WHERE c.relkind = 'r'
                                     AND pg_has_role(r.oid, c.relowner, 'MEMBER')) AS owns
                     FROM pg_roles r WHERE r.rolname = current_user""",
            )
        if row is None or row["bypasses"] or row["owns"]:
            raise RuntimeError("the app must connect as a role that cannot bypass row-level security")

    @asynccontextmanager
    async def reading_as(self, user: User) -> AsyncIterator[Connection]:
        """One transaction in which the database answers as this user. The setting ends with it."""
        await self._close_history()
        async with self.pool.connection() as connection, connection.transaction():
            await connection.execute("SELECT set_config('app.user_id', %s, true)", (user.id,))
            yield connection

    async def _close_history(self) -> None:
        """Before the first read of a day: when a stricter version of a page starts, its older ones close. It is done
        here so that it can't be late. If it fails, nothing is read, and the next read tries again."""
        today = date.today()
        if self._history_closed_on != today:
            async with self.pool.connection() as connection:
                await connection.execute("SELECT close_history(%s)", (today,))
            self._history_closed_on = today

    @asynccontextmanager
    async def anonymous(self) -> AsyncIterator[Connection]:
        """For tables that hold no document text. Under this connection every document is invisible."""
        async with self.pool.connection() as connection, connection.transaction():
            yield connection


async def rows(connection: Connection, query: str, params: Any = None) -> list[dict[str, Any]]:
    cursor = await connection.execute(query.encode(), params)
    return await cursor.fetchall()


async def one(connection: Connection, query: str, params: Any = None) -> dict[str, Any] | None:
    cursor = await connection.execute(query.encode(), params)
    return await cursor.fetchone()


database = Database(settings.app_database_url)
