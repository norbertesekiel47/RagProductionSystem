"""What the worker deletes by the calendar, whether or not there are pages to ingest."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from app.core.settings import settings
from app.ingest.worker import Worker
from tests.world import World


def add_run(world: World, days_old: float, *, recorded: bool = False) -> uuid.UUID:
    run = uuid.uuid4()
    world.sql(
        """INSERT INTO runs (id, user_id, question, mode, model, status, recorded, created_at)
           VALUES (%s, 'new_hire', 'How much leave?', 'agent', 'none', 'verified', %s,
                   now() - make_interval(secs => %s))""",
        (run, recorded, days_old * 86_400),
    )
    world.sql(
        "INSERT INTO run_steps (run_id, n, kind, name, started_ms, duration_ms) VALUES (%s, 0, 'tool', 'search', 0, 1)",
        (run,),
    )
    return run


def kept(world: World) -> set[uuid.UUID]:
    return {run for (run,) in world.sql("SELECT id FROM runs")}


async def work_until(world: World, done: asyncio.Event | None = None, forget_every: float = 86_400) -> None:
    """Run the worker's own loop for a moment, with nothing in the queue."""
    stop = asyncio.Event()
    worker = asyncio.create_task(Worker(world.workers, world.embedder).run_forever(stop, 0.01, forget_every))
    if done is None:
        await asyncio.sleep(0.3)
    else:
        await asyncio.wait_for(done.wait(), 10)
    stop.set()
    await worker


async def test_the_worker_deletes_runs_past_their_days_and_nothing_else(empty: World) -> None:
    days = settings.keep_runs_days
    old, recent = add_run(empty, days + 0.01), add_run(empty, days - 0.01)
    replayed = add_run(empty, days + 1, recorded=True)
    for label, finished in (("old", days + 1), ("recent", days - 1)):
        empty.sql(
            """INSERT INTO jobs (id, payload, label, created_by, status, finished_at)
               VALUES (gen_random_uuid(), '{}', %s, 'admin', 'done', now() - make_interval(days => %s))""",
            (label, finished),
        )
    await work_until(empty)
    assert kept(empty) == {recent}, f"{replayed} is a recording that was played, and that is a question too"
    assert empty.sql("SELECT label FROM jobs") == [("recent",)]
    assert old not in {run for (run,) in empty.sql("SELECT run_id FROM run_steps")}


async def test_it_happens_once_a_day_and_not_on_every_turn(empty: World, monkeypatch: pytest.MonkeyPatch) -> None:
    done, times = asyncio.Event(), 0
    clean = Worker.forget

    async def counted(worker: Worker) -> None:
        nonlocal times
        await clean(worker)
        times += 1
        if times == 3:
            done.set()

    monkeypatch.setattr(Worker, "forget", counted)
    await work_until(empty)
    assert times == 1
    await work_until(empty, done, forget_every=0.05)
    assert times >= 3


async def test_a_failed_clean_up_does_not_stop_the_worker(empty: World, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_: object) -> int:
        raise RuntimeError("the table is locked")

    monkeypatch.setattr("app.ingest.worker.delete_old_runs", broken)
    old = add_run(empty, settings.keep_runs_days + 1)
    await work_until(empty)
    assert kept(empty) == {old}
