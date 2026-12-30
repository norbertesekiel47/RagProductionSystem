"""The ingestion worker: `python -m app.ingest.worker`. Run as many as you like.

It also does what has to happen on a certain day, because it is the only process that is always running and
may change rows: old questions are deleted once a day, and when a new version of a page starts, the older
ones close to the people who can't open it."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import socket
import time
import uuid
from datetime import date

import structlog

from app.core.db import Pool, make_pool
from app.core.settings import settings
from app.ingest import queue
from app.ingest.store import DocumentError, NewDocument, narrow_history, prepare, remove, save
from app.llm.budget import DailyBudget
from app.llm.model import OpenAIModel
from app.llm.vectors import Embedder
from app.runs.store import delete_old_runs

log = structlog.get_logger()
DAY_SECONDS = 86_400


class Worker:
    def __init__(self, pool: Pool, embedder: Embedder, lease_seconds: float = queue.LEASE_SECONDS) -> None:
        self.name = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._pool = pool
        self._embedder = embedder
        self._lease = lease_seconds

    async def run_one(self) -> bool:
        """Take one job and see it through. False when there was nothing to do."""
        async with self._pool.connection() as connection:
            job = await queue.claim(connection, self.name, self._lease)
        if job is None:
            return False
        keeper = asyncio.create_task(self._keep_lease(job))
        try:
            await (self._remove(job) if "remove" in job.payload else self._ingest(job))
        except queue.LeaseLostError:
            log.warning("job_taken_over", job=str(job.id))
        except DocumentError as error:
            await self._fail(job, str(error), retry=False)
        except Exception as error:
            log.exception("job_failed", job=str(job.id))
            await self._fail(job, type(error).__name__, retry=True)
        finally:
            keeper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await keeper
        return True

    async def _try_one(self) -> bool:
        try:
            return await self.run_one()
        except Exception:
            # The database went away. Any job in hand keeps its lease until that runs out, so it is not lost.
            log.exception("database_unreachable")
            return False

    async def _ingest(self, job: queue.Job) -> None:
        async def progress(stage: str) -> None:
            async with self._pool.connection() as connection:
                await queue.renew(connection, job, self.name, stage, self._lease)

        prepared = await prepare(NewDocument.from_payload(job.payload), self._embedder, progress)
        await progress("saving")
        async with self._pool.connection() as connection, connection.transaction():
            result = await save(connection, prepared)
            await queue.finish(connection, job, self.name, result)
        log.info("job_done", job=str(job.id), **result)

    async def _remove(self, job: queue.Job) -> None:
        async with self._pool.connection() as connection, connection.transaction():
            result = await remove(connection, job.payload["remove"])
            await queue.finish(connection, job, self.name, result)
        log.info("page_removed", job=str(job.id), **result)

    async def _fail(self, job: queue.Job, error: str, *, retry: bool) -> None:
        with contextlib.suppress(queue.LeaseLostError):
            async with self._pool.connection() as connection:
                await queue.fail(connection, job, self.name, error, retry=retry)

    async def _keep_lease(self, job: queue.Job) -> None:
        while True:
            await asyncio.sleep(self._lease / 3)
            try:
                async with self._pool.connection() as connection:
                    await queue.renew(connection, job, self.name, None, self._lease)
            except queue.LeaseLostError:
                return
            except Exception:
                # One lost connection must not take the worker down. There is time to try twice more.
                log.exception("lease_not_renewed", job=str(job.id))

    async def forget_old_runs(self) -> None:
        """With several workers each one does this. The later ones find nothing left to delete."""
        try:
            async with self._pool.connection() as connection:
                deleted = await delete_old_runs(connection, settings.keep_runs_days)
        except Exception:
            # Pages still have to be ingested. The next try is tomorrow, or at the next start.
            log.exception("old_runs_not_deleted")
        else:
            log.info("old_runs_deleted", runs=deleted, older_than_days=settings.keep_runs_days)

    async def close_history(self, today: date) -> bool:
        """For a new version that was added before its first day. The others were dealt with as they came in."""
        try:
            async with self._pool.connection() as connection:
                closed = await narrow_history(connection, today)
        except Exception:
            log.exception("history_not_closed")
            return False
        log.info("history_closed", versions=closed, today=today.isoformat())
        return True

    async def run_forever(
        self, stop: asyncio.Event, idle_seconds: float = 1.0, forget_every: float = DAY_SECONDS
    ) -> None:
        forget_at = time.monotonic()
        closed_on: date | None = None
        while not stop.is_set():
            if (today := date.today()) != closed_on and await self.close_history(today):
                closed_on = today
            if time.monotonic() >= forget_at:
                await self.forget_old_runs()
                forget_at = time.monotonic() + forget_every
            if not await self._try_one():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), idle_seconds)


async def main() -> None:
    pool = make_pool(settings.worker_database_url, size=4)
    await pool.open(wait=True, timeout=30)
    model = OpenAIModel(DailyBudget(pool, settings.daily_budget_usd)) if settings.live else None
    stop = asyncio.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    worker = Worker(pool, Embedder(model))
    log.info("worker_ready", worker=worker.name)
    await worker.run_forever(stop)
    await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
