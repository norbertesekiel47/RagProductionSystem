"""The ingestion worker: `python -m app.ingest.worker`. Run as many as you like."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import socket
import uuid

import structlog

from app.core.db import Pool, make_pool
from app.core.settings import settings
from app.ingest import queue
from app.ingest.store import DocumentError, NewDocument, prepare, save
from app.llm.budget import DailyBudget
from app.llm.model import OpenAIModel
from app.llm.vectors import Embedder

log = structlog.get_logger()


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
            await self._ingest(job)
        except queue.LeaseLostError:
            log.warning("job_taken_over", job=str(job.id))
        except DocumentError as error:
            await self._fail(job, str(error), retry=False)
        except Exception as error:
            log.exception("job_failed", job=str(job.id))
            await self._fail(job, type(error).__name__, retry=True)
        finally:
            keeper.cancel()
            with contextlib.suppress(asyncio.CancelledError, queue.LeaseLostError):
                await keeper
        return True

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

    async def _fail(self, job: queue.Job, error: str, *, retry: bool) -> None:
        with contextlib.suppress(queue.LeaseLostError):
            async with self._pool.connection() as connection:
                await queue.fail(connection, job, self.name, error, retry=retry)

    async def _keep_lease(self, job: queue.Job) -> None:
        while True:
            await asyncio.sleep(self._lease / 3)
            async with self._pool.connection() as connection:
                await queue.renew(connection, job, self.name, None, self._lease)

    async def run_forever(self, stop: asyncio.Event, idle_seconds: float = 1.0) -> None:
        while not stop.is_set():
            if not await self.run_one():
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
