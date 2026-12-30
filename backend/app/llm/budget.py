"""A daily spending cap that refuses a call before it is made, across every process that shares the database."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from decimal import Decimal
from typing import Protocol

from app.core.db import Pool, one


class BudgetSpentError(RuntimeError):
    """Today's budget has no room for this call. Nothing was sent."""


class Reservation:
    def __init__(self, amount: Decimal) -> None:
        self.amount = amount
        # If the call dies without telling us its cost, assume it cost everything we set aside.
        self.actual = amount

    def settle(self, actual: Decimal) -> None:
        self.actual = actual


class Budget(Protocol):
    def reserve(self, amount: Decimal) -> AbstractAsyncContextManager[Reservation]: ...


class NoLimit:
    """For offline tools that keep their own count, such as the evaluation runner."""

    def __init__(self) -> None:
        self.spent = Decimal(0)

    @asynccontextmanager
    async def reserve(self, amount: Decimal) -> AsyncIterator[Reservation]:
        reservation = Reservation(amount)
        try:
            yield reservation
        finally:
            self.spent += reservation.actual


class DailyBudget:
    """One row per day holds what was spent and what is set aside for calls in flight."""

    def __init__(self, pool: Pool, cap_usd: Decimal) -> None:
        self._pool = pool
        self.cap_usd = cap_usd

    @asynccontextmanager
    async def reserve(self, amount: Decimal) -> AsyncIterator[Reservation]:
        async with self._pool.connection() as connection:
            await connection.execute("INSERT INTO spend (day) VALUES (current_date) ON CONFLICT DO NOTHING")
            # The check and the reservation are one statement, so two calls cannot both take the last cent.
            row = await one(
                connection,
                """UPDATE spend SET reserved_usd = reserved_usd + %(amount)s
                    WHERE day = current_date AND spent_usd + reserved_usd + %(amount)s <= %(cap)s RETURNING day""",
                {"amount": amount, "cap": self.cap_usd},
            )
        if row is None:
            raise BudgetSpentError("today's budget is used up")
        reservation = Reservation(amount)
        try:
            yield reservation
        finally:
            async with self._pool.connection() as connection:
                await connection.execute(
                    "UPDATE spend SET reserved_usd = reserved_usd - %s, spent_usd = spent_usd + %s WHERE day = %s",
                    (amount, reservation.actual, row["day"]),
                )

    async def today(self) -> tuple[Decimal, Decimal]:
        """(spent so far today, the cap)."""
        async with self._pool.connection() as connection:
            row = await one(connection, "SELECT spent_usd FROM spend WHERE day = current_date")
        return (row["spent_usd"] if row else Decimal(0)), self.cap_usd
