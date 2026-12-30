"""A job queue in Postgres. A worker holds a job by a lease: if the worker dies, the lease runs out and
another worker takes the job. Only the worker that still holds the job can finish it.

A job that has ended keeps no page text. The page is the only copy, so removing it removes the text."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from psycopg.types.json import Jsonb

from app.core.db import Connection, one
from app.core.users import User
from app.ingest.store import NewDocument

LEASE_SECONDS = 60


@dataclass(frozen=True)
class Job:
    id: uuid.UUID
    payload: dict[str, Any]
    attempt: int
    max_attempts: int


class LeaseLostError(RuntimeError):
    """Another worker has taken this job, so this worker's result must be thrown away."""


async def add(connection: Connection, document: NewDocument, user: User) -> uuid.UUID:
    return await _add(connection, document.payload(), document.title, user)


async def add_removal(connection: Connection, document_id: str, title: str, user: User) -> uuid.UUID:
    return await _add(connection, {"remove": document_id}, title, user)


async def _add(connection: Connection, payload: dict[str, Any], label: str, user: User) -> uuid.UUID:
    job_id = uuid.uuid4()
    await connection.execute(
        "INSERT INTO jobs (id, payload, label, created_by) VALUES (%s, %s, %s, %s)",
        (job_id, Jsonb(payload), label, user.id),
    )
    return job_id


async def claim(connection: Connection, worker: str, lease_seconds: float = LEASE_SECONDS) -> Job | None:
    """Take the oldest job that is waiting, or whose worker stopped renewing its lease."""
    await connection.execute(
        """UPDATE jobs SET status = 'failed', finished_at = now(), error = 'every attempt lost its worker',
                  payload = payload - 'body'
            WHERE status = 'running' AND lease_until < now() AND attempts >= max_attempts"""
    )
    row = await one(
        connection,
        """UPDATE jobs SET status = 'running', worker = %(worker)s, attempts = attempts + 1, stage = 'starting',
                  lease_until = now() + make_interval(secs => %(lease)s)
            WHERE id = (SELECT id FROM jobs
                         WHERE status = 'queued' OR (status = 'running' AND lease_until < now())
                         ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING id, payload, attempts, max_attempts""",
        {"worker": worker, "lease": lease_seconds},
    )
    return Job(row["id"], row["payload"], row["attempts"], row["max_attempts"]) if row else None


async def renew(
    connection: Connection, job: Job, worker: str, stage: str | None = None, lease_seconds: float = LEASE_SECONDS
) -> None:
    await _held(
        connection,
        """UPDATE jobs SET lease_until = now() + make_interval(secs => %(lease)s),
                  stage = coalesce(%(stage)s, stage)""",
        job,
        worker,
        {"lease": lease_seconds, "stage": stage},
    )


async def finish(connection: Connection, job: Job, worker: str, result: dict[str, Any]) -> None:
    """Call this in the same transaction as the document rows: both land, or neither does."""
    await _held(
        connection,
        """UPDATE jobs SET status = 'done', stage = 'done', finished_at = now(), error = NULL, result = %(result)s,
                  payload = payload - 'body'""",
        job,
        worker,
        {"result": Jsonb(result)},
    )


async def fail(connection: Connection, job: Job, worker: str, error: str, *, retry: bool) -> None:
    again = retry and job.attempt < job.max_attempts
    await _held(
        connection,
        """UPDATE jobs SET status = %(status)s, error = %(error)s, stage = '', lease_until = NULL,
                  finished_at = CASE WHEN %(status)s = 'failed' THEN now() END,
                  payload = CASE WHEN %(status)s = 'failed' THEN payload - 'body' ELSE payload END""",
        job,
        worker,
        {"status": "queued" if again else "failed", "error": error[:500]},
    )


async def delete_old(connection: Connection, days: int) -> int:
    cursor = await connection.execute("DELETE FROM jobs WHERE finished_at < now() - make_interval(days => %s)", (days,))
    return cursor.rowcount


async def _held(connection: Connection, update: str, job: Job, worker: str, params: dict[str, Any]) -> None:
    """Run an update only if this worker, on this attempt, still holds the job."""
    row = await one(
        connection,
        update
        + " WHERE id = %(id)s AND status = 'running' AND worker = %(worker)s AND attempts = %(attempt)s RETURNING id",
        {**params, "id": job.id, "worker": worker, "attempt": job.attempt},
    )
    if row is None:
        raise LeaseLostError(str(job.id))
