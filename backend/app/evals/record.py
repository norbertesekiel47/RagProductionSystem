"""Record the demo questions, asked by everyone, so the app has something to show with no API key."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.agent.answer import Answer
from app.agent.events import Event
from app.agent.graph import Context, run_agent
from app.agent.tools import Toolbox
from app.core.db import Database
from app.core.users import DEMO_USERS, User
from app.evals.dataset import EVALS
from app.llm.model import Model
from app.llm.vectors import Embedder
from app.runs.recorded import Recording, capture


async def record(database: Database, model: Model, embedder: Embedder, parallel: int = 8) -> list[Recording]:
    plan: dict[str, list[str]] = json.loads((EVALS / "demo_questions.json").read_text())
    questions = list(dict.fromkeys(question for group in plan.values() for question in group))
    gate = asyncio.Semaphore(parallel)

    async def one(user: User, question: str) -> dict[str, Any]:
        events: list[Event] = []
        answer = Answer("stopped")
        async with gate:
            async for event in run_agent(Context(question, Toolbox(user, database, embedder), model)):
                if isinstance(event, Answer):
                    answer = event
                elif isinstance(event, Event):
                    events.append(event)
        return {**capture(user.id, question, "agent", events, answer), "suggested": question in plan[user.id]}

    # Their own questions come first, in the order of the plan, because the app offers them in this order.
    asked = [(user, question) for user in DEMO_USERS for question in dict.fromkeys([*plan[user.id], *questions])]
    return list(await asyncio.gather(*(one(user, question) for user, question in asked)))
