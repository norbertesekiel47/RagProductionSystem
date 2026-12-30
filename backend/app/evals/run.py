"""Answer the evaluation questions with one system and write every answer to a file."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.agent.answer import Answer
from app.agent.events import Event
from app.agent.graph import Context, Limits, run_agent
from app.agent.plain import run_plain
from app.agent.tools import Toolbox
from app.core.db import Database
from app.core.users import DEMO_USERS
from app.evals.dataset import RESULTS, Question
from app.evals.metrics import met_at
from app.llm.model import Model, ModelError
from app.llm.prices import Usage
from app.llm.vectors import Embedder
from app.retrieval.search import Hit, Weights

PEOPLE = {user.id: user for user in DEMO_USERS}


@dataclass(frozen=True)
class System:
    """One way of answering. The name is the file name of its results."""

    name: str
    mode: str
    model: str
    effort: str = "low"
    weights: Weights = field(default_factory=Weights)
    limits: Limits = field(default_factory=Limits)


async def answer_one(
    system: System, question: Question, database: Database, model: Model, embedder: Embedder
) -> dict[str, Any]:
    toolbox = Toolbox(PEOPLE[question.persona], database, embedder, system.weights)
    context = Context(question.question, toolbox, model, system.model, system.effort, system.limits)
    used, hits, tools = Usage(), dict[str, Hit](), list[str]()
    answer, error = Answer("stopped"), None
    try:
        async with asyncio.timeout(system.limits.seconds):
            async for event in (run_agent if system.mode == "agent" else run_plain)(context):
                if isinstance(event, Answer):
                    answer = event
                elif isinstance(event, Event) and event.phase == "end":
                    used += event.usage
                    hits |= {hit.chunk_id: hit for hit in event.hits if hit.chunk_id not in hits}
                    if event.kind == "tool":
                        tools.append(event.name)
    except (ModelError, TimeoutError) as problem:
        error = f"{type(problem).__name__}: {problem}"
    seconds = time.monotonic() - context.started
    cited = {c.chunk_id for sentence in answer.sentences for c in sentence.citations}
    return {
        "id": question.id,
        "status": answer.status,
        "text": answer.text,
        "refused": answer.status == "not_found",
        "error": error,
        "read": met_at(question.needs, [(hit.document_id, hit.body) for hit in hits.values()]),
        "cited": met_at(question.needs, [(hit.document_id, hit.body) for key, hit in hits.items() if key in cited]),
        "citations": [
            {"document_id": c.document_id, "quote": c.quote}
            for sentence in answer.sentences
            for c in sentence.citations
        ],
        "tools": tools,
        "input_tokens": used.input_tokens,
        "output_tokens": used.output_tokens,
        "cost_usd": float(used.cost_usd),
        "seconds": round(seconds, 3),
    }


async def run_system(
    system: System,
    questions: Sequence[Question],
    database: Database,
    model: Model,
    embedder: Embedder,
    parallel: int = 4,
) -> Path:
    gate = asyncio.Semaphore(parallel)

    async def one(question: Question) -> dict[str, Any]:
        async with gate:
            return await answer_one(system, question, database, model, embedder)

    answers = await asyncio.gather(*(one(question) for question in questions))
    return write(system.name, answers)


def write(name: str, answers: Sequence[dict[str, Any]]) -> Path:
    path = RESULTS / "answers" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(answer, ensure_ascii=False) + "\n" for answer in answers))
    return path


def read(name: str) -> dict[str, dict[str, Any]]:
    lines = (RESULTS / "answers" / f"{name}.jsonl").read_text().splitlines()
    return {row["id"]: row for row in map(json.loads, lines)}
