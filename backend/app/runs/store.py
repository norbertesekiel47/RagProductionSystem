"""Save and read back answered questions. Steps are stored without document text: when someone opens a
trace, its passages are read again under that person's own access."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from psycopg.types.json import Jsonb

from app.agent.answer import Answer
from app.agent.events import Event
from app.core.db import Connection, one, rows
from app.core.users import User
from app.llm.prices import Usage


@dataclass
class Recorder:
    """Collects the steps of one run and works out its totals."""

    user: User
    question: str
    mode: str
    model: str
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    started: float = field(default_factory=time.monotonic)
    steps: list[Event] = field(default_factory=list)

    def add(self, event: Event) -> None:
        if event.phase == "end":
            self.steps.append(event)

    @property
    def usage(self) -> Usage:
        return sum((event.usage for event in self.steps), Usage())

    @property
    def chunk_ids(self) -> list[str]:
        return list(dict.fromkeys(hit.chunk_id for event in self.steps for hit in event.hits))

    def latency_ms(self) -> int:
        return round((time.monotonic() - self.started) * 1000)

    async def save(self, connection: Connection, answer: Answer, *, recorded: bool = False) -> dict[str, Any]:
        """Write the run. Call it inside `reading_as(user)`: the database checks that the run is theirs."""
        used, latency = self.usage, self.latency_ms()
        await connection.execute(
            """INSERT INTO runs (id, user_id, question, mode, model, status, recorded, answer, chunk_ids,
                                 input_tokens, output_tokens, cost_usd, latency_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                self.id,
                self.user.id,
                self.question,
                self.mode,
                self.model,
                answer.status,
                recorded,
                Jsonb(answer.as_dict()),
                self.chunk_ids,
                used.input_tokens,
                used.output_tokens,
                used.cost_usd,
                latency,
            ),
        )
        async with connection.cursor() as cursor:
            await cursor.executemany(
                """INSERT INTO run_steps (run_id, n, kind, name, input, output, started_ms, duration_ms,
                                          input_tokens, output_tokens, cost_usd)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (
                        self.id,
                        n,
                        event.kind,
                        event.name,
                        Jsonb(event.input),
                        Jsonb({**event.output, **({"error": event.error} if event.error else {})}),
                        max(0, round((event.at - self.started) * 1000)),
                        event.duration_ms,
                        event.usage.input_tokens,
                        event.usage.output_tokens,
                        event.usage.cost_usd,
                    )
                    for n, event in enumerate(self.steps)
                ],
            )
        return self.totals(latency)

    def totals(self, latency_ms: int) -> dict[str, Any]:
        used = self.usage
        return {
            "input_tokens": used.input_tokens,
            "output_tokens": used.output_tokens,
            "cost_usd": float(used.cost_usd),
            "latency_ms": latency_ms,
            "model": self.model,
        }


async def list_runs(connection: Connection, limit: int = 50) -> list[dict[str, Any]]:
    return await rows(
        connection,
        """SELECT r.id, r.question, r.mode, r.model, r.status, r.recorded, r.cost_usd::float, r.latency_ms,
                  r.created_at, r.input_tokens + r.output_tokens AS tokens, u.name AS asked_by,
                  u.title AS asked_by_title,
                  (SELECT count(*) FROM run_steps s WHERE s.run_id = r.id) AS steps
             FROM runs r JOIN users u ON u.id = r.user_id ORDER BY r.created_at DESC LIMIT %s""",
        (limit,),
    )


async def read_run(connection: Connection, run_id: uuid.UUID) -> dict[str, Any] | None:
    """One run with its steps and the passages it read. None when it is not theirs, or no longer theirs."""
    run = await one(
        connection,
        """SELECT r.id, r.question, r.mode, r.model, r.status, r.recorded, r.answer, r.chunk_ids,
                  r.input_tokens, r.output_tokens, r.cost_usd::float, r.latency_ms, r.created_at,
                  u.name AS asked_by, u.title AS asked_by_title
             FROM runs r JOIN users u ON u.id = r.user_id WHERE r.id = %s""",
        (run_id,),
    )
    if run is None:
        return None
    run["steps"] = await rows(
        connection,
        """SELECT n, kind, name, input, output, started_ms, duration_ms, input_tokens, output_tokens, cost_usd::float
             FROM run_steps WHERE run_id = %s ORDER BY n""",
        (run_id,),
    )
    return run


async def delete_old_runs(connection: Connection, days: int, now: datetime | None = None) -> int:
    """Questions can be personal, so they are not kept for ever. Runs as the worker."""
    cursor = await connection.execute(
        "DELETE FROM runs WHERE NOT recorded AND created_at < %s::timestamptz - make_interval(days => %s)",
        (now or datetime.now(UTC), days),
    )
    return cursor.rowcount
