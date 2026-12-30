"""The job queue: a job is done once, by whoever holds it, however the workers die."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any

import psycopg
import pytest

from app.ingest import queue
from app.ingest.queue import LeaseLostError
from app.ingest.store import NewDocument, prepare, save
from app.ingest.worker import Worker
from app.llm.vectors import Vector
from tests.databases import BACKEND
from tests.fakes import ScriptedModel, WordEmbedder
from tests.pages import LEAVE_2024, LEAVE_2025, page
from tests.world import PEOPLE, World


async def submit(world: World, document: NewDocument, max_attempts: int = 3) -> uuid.UUID:
    async with world.database.reading_as(PEOPLE["admin"]) as connection:
        job = await queue.add(connection, document, PEOPLE["admin"])
    world.sql("UPDATE jobs SET max_attempts = %s WHERE id = %s", [max_attempts, job])
    return job


def job_row(world: World, job: uuid.UUID) -> dict[str, Any]:
    columns = "status, attempts, error, result, finished_at IS NOT NULL"
    (row,) = world.sql(f"SELECT {columns} FROM jobs WHERE id = %s", [job])
    return dict(zip(("status", "attempts", "error", "result", "finished"), row, strict=True))


def stored(world: World) -> list[tuple[str, int]]:
    """Each page with its number of passages."""
    return world.sql(
        """SELECT d.id, count(c.id) FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
            GROUP BY d.id ORDER BY d.id"""
    )


async def test_a_job_is_ingested_and_marked_done(empty: World) -> None:
    job = await submit(empty, LEAVE_2025)
    worker = Worker(empty.workers, empty.embedder)
    assert await worker.run_one() is True
    assert await worker.run_one() is False, "nothing is left to do"
    done = job_row(empty, job)
    assert (done["status"], done["attempts"], done["error"], done["finished"]) == ("done", 1, None, True)
    assert done["result"] == {"document_id": "leave@2025-06-01", "passages": 2, "changed": True}
    assert stored(empty) == [("leave@2025-06-01", 2)]


async def test_many_workers_share_the_jobs_without_doing_one_twice(empty: World) -> None:
    jobs = [await submit(empty, page(f"page-{n}", f"This is page number {n}.")) for n in range(12)]

    async def work() -> int:
        worker, done = Worker(empty.workers, empty.embedder), 0
        while await worker.run_one():
            done += 1
        return done

    counts = await asyncio.gather(*(work() for _ in range(5)))
    assert sum(counts) == 12
    assert {(job_row(empty, job)["status"], job_row(empty, job)["attempts"]) for job in jobs} == {("done", 1)}
    assert len(stored(empty)) == 12


# ---------------------------------------------------------------- workers that die

_WORKER_THAT_HANGS = """
import asyncio, sys
from app.core.db import make_pool
from app.core.settings import settings
from app.ingest.worker import Worker
from tests.fakes import WordEmbedder

class Hangs(WordEmbedder):
    async def embed(self, texts, *, remember=False):
        print("claimed", flush=True)
        await asyncio.sleep(600)

async def main():
    pool = make_pool(settings.worker_database_url, size=2)
    await pool.open(wait=True)
    await Worker(pool, Hangs(), lease_seconds=1.5).run_one()

asyncio.run(main())
"""


async def test_a_killed_worker_is_replaced_and_the_job_is_done_once(empty: World) -> None:
    job = await submit(empty, LEAVE_2025)
    process = subprocess.Popen(  # noqa: ASYNC220, S603 - our own code, in a process we can really kill
        [sys.executable, "-c", _WORKER_THAT_HANGS],
        cwd=BACKEND,
        env={**os.environ, "OWNER_DATABASE_URL": empty.url},
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert (await asyncio.to_thread(process.stdout.readline)).strip() == "claimed"

    second = Worker(empty.workers, empty.embedder)
    await asyncio.sleep(1.8)
    assert await second.run_one() is False, "the first worker is alive, so it has renewed its lease of 1.5 seconds"

    process.send_signal(signal.SIGKILL)
    await asyncio.to_thread(process.wait)
    assert (job_row(empty, job)["status"], stored(empty)) == ("running", [])

    async with asyncio.timeout(15):
        while not await second.run_one():  # noqa: ASYNC110 - the lease ends in the database, which sends no event
            await asyncio.sleep(0.1)
    done = job_row(empty, job)
    assert (done["status"], done["attempts"]) == ("done", 2)
    assert stored(empty) == [("leave@2025-06-01", 2)]
    assert await second.run_one() is False


class Slow(WordEmbedder):
    """Holds the first worker in the middle of its job until the test lets go."""

    def __init__(self) -> None:
        super().__init__()
        self.reached, self.go_on = asyncio.Event(), asyncio.Event()

    async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
        self.reached.set()
        await self.go_on.wait()
        return await super().embed(texts)


async def test_a_late_worker_whose_job_was_taken_cannot_write(empty: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """The late worker holds an older reading of the job, so if it could write, the wrong text would win."""

    async def frozen(worker: Worker, job: queue.Job) -> None:
        await asyncio.Event().wait()

    job = await submit(empty, page("leave", "OLD TEXT from the late worker.", day="2025-06-01"))
    slow = Slow()
    late = Worker(empty.workers, slow, lease_seconds=0.2)
    monkeypatch.setattr(late, "_keep_lease", lambda job: frozen(late, job))  # as if its machine was paused
    running = asyncio.create_task(late.run_one())
    await slow.reached.wait()
    empty.sql("UPDATE jobs SET payload = jsonb_set(payload, '{body}', '\"NEW TEXT from the second worker.\"')")
    await asyncio.sleep(0.3)

    assert await Worker(empty.workers, empty.embedder).run_one() is True
    after_second = job_row(empty, job)
    slow.go_on.set()
    await running

    assert empty.sql("SELECT body FROM documents") == [("NEW TEXT from the second worker.",)]
    assert job_row(empty, job) == after_second
    assert (after_second["status"], after_second["attempts"]) == ("done", 2)


async def test_a_worker_that_lost_its_lease_while_writing_leaves_nothing_behind(empty: World) -> None:
    await submit(empty, LEAVE_2025)
    async with empty.workers.connection() as connection:
        late = await queue.claim(connection, "late", lease_seconds=0)
    async with empty.workers.connection() as connection:
        assert await queue.claim(connection, "second") is not None
    assert late is not None
    prepared = await prepare(LEAVE_2025, empty.embedder)
    with pytest.raises(LeaseLostError):
        async with empty.workers.connection() as connection, connection.transaction():
            result = await save(connection, prepared)
            await queue.finish(connection, late, "late", result)
    assert stored(empty) == []


async def test_a_worker_whose_job_is_taken_during_the_save_undoes_the_save(
    empty: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same as above, through the worker itself: the page and the end of the job are one transaction."""
    job = await submit(empty, LEAVE_2025)

    async def saved_too_late(connection: Any, prepared: Any) -> dict[str, Any]:
        result = await save(connection, prepared)
        empty.sql("UPDATE jobs SET worker = 'second', attempts = attempts + 1 WHERE id = %s RETURNING id", [job])
        return result

    monkeypatch.setattr("app.ingest.worker.save", saved_too_late)
    await Worker(empty.workers, empty.embedder).run_one()
    assert stored(empty) == []
    assert (job_row(empty, job)["status"], job_row(empty, job)["attempts"]) == ("running", 2)


@pytest.mark.parametrize("action", ["renew", "finish", "fail"])
async def test_the_same_worker_on_an_older_attempt_is_also_locked_out(empty: World, action: str) -> None:
    """A worker can lose a job and claim it again. What its first try left behind must not count for the second."""
    job = await submit(empty, LEAVE_2025)
    async with empty.workers.connection() as connection:
        first = await queue.claim(connection, "same", lease_seconds=0)
    async with empty.workers.connection() as connection:
        await queue.claim(connection, "same")
    assert first is not None
    before = job_row(empty, job)
    with pytest.raises(LeaseLostError):
        async with empty.workers.connection() as connection:
            if action == "renew":
                await queue.renew(connection, first, "same")
            elif action == "finish":
                await queue.finish(connection, first, "same", {})
            else:
                await queue.fail(connection, first, "same", "late", retry=True)
    assert job_row(empty, job) == before


# ---------------------------------------------------------------- jobs that fail


class Broken(WordEmbedder):
    async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
        raise ConnectionError("the provider is down")


async def test_a_failing_job_is_retried_up_to_its_limit_and_then_failed(empty: World) -> None:
    job = await submit(empty, LEAVE_2025, max_attempts=3)
    worker = Worker(empty.workers, Broken())
    seen = []
    while await worker.run_one():
        seen.append(job_row(empty, job)["status"])
    assert seen == ["queued", "queued", "failed"]
    failed = job_row(empty, job)
    assert (failed["attempts"], failed["error"], failed["finished"]) == (3, "ConnectionError", True)
    assert stored(empty) == []


async def test_a_job_that_kills_every_worker_ends_as_failed(empty: World) -> None:
    job = await submit(empty, LEAVE_2025, max_attempts=2)
    for _ in range(2):
        async with empty.workers.connection() as connection:
            assert await queue.claim(connection, "doomed", lease_seconds=0) is not None
    assert await Worker(empty.workers, empty.embedder).run_one() is False
    failed = job_row(empty, job)
    assert (failed["status"], failed["error"]) == ("failed", "every attempt lost its worker")


@pytest.mark.parametrize("end", ["done", "failed", "lost"])
async def test_a_job_that_ended_keeps_no_text_of_the_page(empty: World, end: str) -> None:
    """Otherwise the text of a page would outlive its removal. A job that is tried again still needs it."""
    await submit(empty, LEAVE_2025, max_attempts=2)
    async with empty.workers.connection() as connection:
        job = await queue.claim(connection, "one", lease_seconds=0 if end == "lost" else 60)
        assert job is not None
        if end == "done":
            await queue.finish(connection, job, "one", {})
        else:
            await queue.fail(connection, job, "one", "a hiccup", retry=True)
            assert empty.sql("SELECT payload->>'body' FROM jobs") == [(LEAVE_2025.body,)]
            again = await queue.claim(connection, "two", lease_seconds=-1 if end == "lost" else 60)
            assert again is not None
            if end == "failed":
                await queue.fail(connection, again, "two", "a hiccup", retry=True)
            else:
                assert await queue.claim(connection, "three") is None
    assert empty.sql("SELECT payload ? 'body', payload->>'title', status FROM jobs") == [
        (False, "Leave", "done" if end == "done" else "failed")
    ]


async def test_a_page_that_can_never_work_is_not_retried(empty: World) -> None:
    job = await submit(empty, page("empty", "# Only a heading\n"))
    await Worker(empty.workers, empty.embedder).run_one()
    failed = job_row(empty, job)
    assert (failed["status"], failed["attempts"]) == ("failed", 1)
    assert failed["error"] == "the document has headings but no text"


async def test_a_missed_lease_renewal_does_not_stop_the_worker(empty: World, monkeypatch: pytest.MonkeyPatch) -> None:
    renew, missed = queue.renew, 0

    async def flaky(connection: Any, job: queue.Job, worker: str, stage: str | None = None, *rest: Any) -> None:
        nonlocal missed
        if stage is None:  # the background renewal, not a progress report
            missed += 1
            raise psycopg.OperationalError("connection lost")
        await renew(connection, job, worker, stage, *rest)

    class Unhurried(WordEmbedder):
        async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
            await asyncio.sleep(0.5)
            return await super().embed(texts)

    monkeypatch.setattr(queue, "renew", flaky)
    job = await submit(empty, LEAVE_2025)
    assert await Worker(empty.workers, Unhurried(), lease_seconds=0.6).run_one() is True
    assert missed >= 1
    assert job_row(empty, job)["status"] == "done"


async def test_the_worker_carries_on_after_losing_the_database_once(
    empty: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim, lost, stop = queue.claim, 0, asyncio.Event()

    async def claims(*args: Any) -> queue.Job | None:
        nonlocal lost
        if lost == 0:
            lost += 1
            raise psycopg.OperationalError("connection lost")
        taken = await claim(*args)
        if taken is None:
            stop.set()  # nothing left to do
        return taken

    monkeypatch.setattr(queue, "claim", claims)
    job = await submit(empty, LEAVE_2025)
    async with asyncio.timeout(20):
        await Worker(empty.workers, empty.embedder).run_forever(stop, idle_seconds=0.01)
    assert (lost, job_row(empty, job)["status"]) == (1, "done")


async def test_one_bad_job_does_not_hold_up_the_next(empty: World) -> None:
    await submit(empty, page("empty", "# Only a heading\n"))
    good = await submit(empty, LEAVE_2024)
    worker = Worker(empty.workers, empty.embedder)
    while await worker.run_one():
        pass
    assert job_row(empty, good)["status"] == "done"


async def test_the_page_an_admin_adds_is_searchable_after_the_worker_ran(empty: World) -> None:
    new = {
        "title": "Parking", "source": "parking", "groups": ["everyone"], "effective_from": "2026-01-01",
        "body": "# Parking\n\nThe garage closes at 22:00 every evening.",
    }  # fmt: skip
    async with empty.client("admin", ScriptedModel()) as client:
        accepted = await client.post("/api/documents", json=new)
        assert accepted.status_code == 202
        assert accepted.json()["document_id"] == "parking@2026-01-01"
        assert (await client.get("/api/jobs")).json()["jobs"][0]["status"] == "queued"
        await Worker(empty.workers, empty.embedder).run_one()
        assert (await client.get("/api/jobs")).json()["jobs"][0]["status"] == "done"
    async with empty.client("new_hire") as client:
        opened = (await client.get("/api/documents/parking@2026-01-01")).json()
    assert opened["body"] == new["body"]
    assert opened["effective_from"] == date(2026, 1, 1).isoformat()


async def test_the_page_an_admin_removes_is_gone_after_the_worker_ran(empty: World) -> None:
    await empty.add(LEAVE_2024, LEAVE_2025)
    path = "/api/documents/leave@2025-06-01"
    async with empty.client("admin") as client:
        assert (await client.delete("/api/documents/leave@1999-01-01")).status_code == 404
        accepted = await client.delete(path)
        assert (accepted.status_code, accepted.json()["document_id"]) == (202, "leave@2025-06-01")
        assert (await client.get(path)).status_code == 200, "nothing changes until the worker gets to it"
        await Worker(empty.workers, empty.embedder).run_one()
        (job,) = (await client.get("/api/jobs")).json()["jobs"]
        assert (job["status"], job["removal"], job["label"]) == ("done", True, "Leave")
        assert (await client.get(path)).status_code == 404
        assert (await client.get("/api/documents/leave@2024-01-01")).json()["current"] is True
