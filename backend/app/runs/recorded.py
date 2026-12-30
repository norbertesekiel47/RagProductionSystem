"""Recorded runs, so the demo works with no API key. A recording belongs to the person it was made for,
holds passage ids rather than passages, and is always shown as a recording."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import asdict
from decimal import Decimal
from functools import cache
from typing import Any

from app.agent.answer import Answer, Citation, Sentence
from app.agent.events import Event
from app.core.db import Database
from app.core.settings import ROOT
from app.core.users import DEMO_USERS, User
from app.llm.prices import Usage
from app.retrieval.search import load

PATH = ROOT / "evals" / "recorded.json"
Recording = dict[str, Any]


def _key(user_id: str, question: str, mode: str) -> str:
    return f"{user_id}|{mode}|{re.sub(r'[^a-z0-9]+', ' ', question.lower()).strip()}"


@cache
def _recordings() -> dict[str, Recording]:
    if not PATH.exists():
        return {}
    return {_key(r["user_id"], r["question"], r["mode"]): r for r in json.loads(PATH.read_text())}


def find(user_id: str, question: str, mode: str) -> Recording | None:
    return _recordings().get(_key(user_id, question, mode))


def suggested(user_id: str) -> list[str]:
    """Questions to offer this person first. Every one of them has a recorded answer."""
    return [r["question"] for r in _recordings().values() if r["user_id"] == user_id and r["suggested"]]


def contrast(user_id: str) -> dict[str, str] | None:
    """One of this person's questions that someone else gets a different answer to: one is answered, and the other is
    told that nothing was found. It is what the app is for, so the first screen offers to ask it as both."""
    for question in suggested(user_id):
        for other in DEMO_USERS:
            pair = [find(person, question, "agent") for person in (user_id, other.id)]
            if {recording["answer"]["status"] for recording in pair if recording} == {"verified", "not_found"}:
                return {"question": question, "other": other.id}
    return None


def capture(user_id: str, question: str, mode: str, events: list[Event], answer: Answer) -> Recording:
    return {
        "user_id": user_id,
        "question": question,
        "mode": mode,
        "answer": answer.as_dict(),
        "steps": [
            {
                "kind": event.kind,
                "name": event.name,
                "input": event.input,
                "output": event.output,
                "duration_ms": event.duration_ms,
                "usage": {**asdict(event.usage), "cost_usd": str(event.usage.cost_usd)},
                "chunk_ids": [hit.chunk_id for hit in event.hits],
            }
            for event in events
            if event.phase == "end"
        ],
    }


async def replay(recording: Recording, database: Database, user: User) -> AsyncIterator[Event | Answer]:
    """Play the steps back at half their real length. Passages are read now, as this person."""
    seen: set[str] = set()
    needed = {item for step in recording["steps"] for item in step["chunk_ids"]}
    async with database.reading_as(user) as connection:
        if needed - (await load(connection, list(needed))).keys():
            # The same rule as for saved runs: lose access to one passage and the recording is gone. Its
            # searches and notes can repeat what a page says, so they are not played either.
            yield Answer("not_found")
            return
    for step in recording["steps"]:
        started = time.monotonic()
        yield Event("start", step["kind"], step["name"], step["input"], started)
        await asyncio.sleep(min(step["duration_ms"], 2_000) / 2_000)
        async with database.reading_as(user) as connection:
            hits = await load(connection, step["chunk_ids"])
        seen |= hits.keys()
        yield Event(
            "end",
            step["kind"],
            step["name"],
            step["input"],
            started,
            output=step["output"],
            duration_ms=step["duration_ms"],
            usage=Usage(**{**step["usage"], "cost_usd": Decimal(step["usage"]["cost_usd"])}),
            hits=[hits[item] for item in step["chunk_ids"] if item in hits],
        )
    answer = _answer(recording["answer"])
    # If this person has lost access to a cited passage since the recording, they get what a live run would give.
    cited = {citation.chunk_id for sentence in answer.sentences for citation in sentence.citations}
    yield answer if cited <= seen else Answer("not_found")


def _answer(stored: dict[str, Any]) -> Answer:
    sentences = tuple(
        Sentence(
            text=sentence["text"],
            citations=tuple(Citation(**citation) for citation in sentence["citations"]),
            calculation=sentence["calculation"],
            problems=tuple(sentence["problems"]),
        )
        for sentence in stored["sentences"]
    )
    return Answer(stored["status"], sentences, tuple(stored["notes"]))
