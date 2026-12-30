"""Answer one question for one person: pick the way to answer, stream the steps, save the run."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, Literal

import structlog

from app.agent.answer import Answer
from app.agent.events import Event
from app.agent.graph import Context, run_agent
from app.agent.plain import run_plain
from app.agent.tools import Toolbox
from app.core.settings import settings
from app.core.users import User
from app.llm.budget import BudgetSpentError
from app.llm.model import ModelError
from app.runs import recorded
from app.runs.store import Recorder
from app.services import Services

log = structlog.get_logger()
Mode = Literal["agent", "plain"]
Message = tuple[str, dict[str, Any]]

PROBLEMS = {
    BudgetSpentError: "Today's demo budget is used up. It resets at midnight UTC. Recorded questions still work.",
    ModelError: "The language model did not reply. Nothing was answered, so please try again.",
}


async def answer(services: Services, user: User, question: str, mode: Mode) -> AsyncIterator[Message]:
    """Yield (event name, data) pairs: `run`, then `step` and `step_done`, then `answer` or `error`."""
    stored = recorded.find(user.id, question, mode)
    if services.model is None and stored is None:
        async for message in _search_only(services, user, question):
            yield message
        return
    recorder = Recorder(user, question, mode, settings.answer_model)
    use_recording = stored is not None and services.model is None
    yield "run", {"id": str(recorder.id), "recorded": use_recording, "mode": mode}

    if use_recording and stored is not None:
        events = recorded.replay(stored, services.database, user)
    else:
        assert services.model is not None  # noqa: S101 - narrowed above, for the type checker
        toolbox = Toolbox(user, services.database, services.embedder)
        context = Context(question, toolbox, services.model)
        events = (run_agent if mode == "agent" else run_plain)(context)

    result = Answer("stopped")
    try:
        async with asyncio.timeout(settings.agent_max_seconds):
            async for event in events:
                if isinstance(event, Answer):
                    result = event
                else:
                    recorder.add(event)
                    yield ("step" if event.phase == "start" else "step_done"), shown_event(event)
    except TimeoutError:
        log.warning("run_timed_out", run=str(recorder.id))
    except (BudgetSpentError, ModelError) as error:
        log.warning("run_failed", run=str(recorder.id), error=str(error))
        yield "error", {"message": PROBLEMS[type(error)]}
        return
    async with services.database.reading_as(user) as connection:
        totals = await recorder.save(connection, result, recorded=use_recording)
    yield "answer", {**result.as_dict(), "run_id": str(recorder.id), "totals": totals}


async def _search_only(services: Services, user: User, question: str) -> AsyncIterator[Message]:
    recorder = Recorder(user, question, "search", "none")
    yield "run", {"id": str(recorder.id), "recorded": False, "mode": "search"}
    toolbox = Toolbox(user, services.database, services.embedder)
    result = await toolbox.search(question)
    event = Event("end", "tool", "search", {"query": question, "as_of": None}, recorder.started)
    event.output, event.hits, event.duration_ms = result.for_trace, result.hits, recorder.latency_ms()
    recorder.add(event)
    yield "step_done", shown_event(event)
    final = Answer("search_only")
    async with services.database.reading_as(user) as connection:
        totals = await recorder.save(connection, final)
    yield "answer", {**final.as_dict(), "run_id": str(recorder.id), "totals": totals}


def shown_event(event: Event) -> dict[str, Any]:
    """An event for the screen. The hits were read as this person, so their text may be shown to them."""
    return {
        "kind": event.kind,
        "name": event.name,
        "input": event.input,
        "output": {key: value for key, value in event.output.items() if key != "hits"},
        "duration_ms": event.duration_ms,
        "tokens": event.usage.total_tokens,
        "cost_usd": float(event.usage.cost_usd),
        "error": event.error,
        "hits": [
            {
                "chunk_id": hit.chunk_id,
                "document_id": hit.document_id,
                "title": hit.title,
                "heading": hit.heading,
                "effective_from": hit.effective_from.isoformat(),
                "current": hit.effective_to is None,
                "snippet": hit.body[:220],
            }
            for hit in event.hits
        ],
    }
