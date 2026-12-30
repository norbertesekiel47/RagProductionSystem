"""Answer one question for one person: pick the way to answer, stream the steps, save the run."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any, Literal

import structlog
from anyio import CancelScope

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

# Five times what the dearest question in the evaluation cost. With less than this left, no answer is started.
ROOM_FOR_ONE = Decimal("0.01")
NO_KEY = "No API key is set."
FOUND_NOTHING = "The search found nothing."
LEFT = "The person stopped it, or left."
SPENT = "Today's demo budget is used up. It resets at midnight UTC."
PROBLEMS = {
    BudgetSpentError: SPENT,
    ModelError: "The language model did not reply. Nothing was answered, so please try again.",
}


async def answer(services: Services, user: User, question: str, mode: Mode) -> AsyncIterator[Message]:
    """Yield (event name, data) pairs: `run`, then `step` and `step_done`, then `answer` or `error`."""
    model = services.model
    if model is not None and not await services.budget.has_room(ROOM_FOR_ONE):
        model = None
    stored = recorded.find(user.id, question, mode) if model is None else None
    recorder = Recorder(user, question, mode, settings.answer_model)
    if model is not None:
        context = Context(question, Toolbox(user, services.database, services.embedder), model)
        events = (run_agent if mode == "agent" else run_plain)(context)
    elif stored is not None:
        events = recorded.replay(stored, services.database, user)
    else:
        async for message in _search_only(services, user, question, NO_KEY if services.model is None else SPENT):
            yield message
        return
    yield "run", {"id": str(recorder.id), "recorded": stored is not None, "mode": mode}

    async def save(final: Answer) -> dict[str, Any]:
        async with services.database.reading_as(user) as connection:
            return await recorder.save(connection, final, recorded=stored is not None)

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
        if any(not step.error for step in recorder.steps):  # A run that got nowhere is not worth a row.
            await save(Answer("cut_off", notes=(PROBLEMS[type(error)],)))
        yield "error", {"message": PROBLEMS[type(error)]}
        return
    except (asyncio.CancelledError, GeneratorExit):
        # The steps so far were paid for, so they belong in the list of runs. Leaving cancels every later wait.
        with CancelScope(shield=True):
            await save(Answer("cut_off", notes=(LEFT,)))
        raise
    totals = await save(result)
    yield "answer", {**result.as_dict(), "run_id": str(recorder.id), "totals": totals}


async def _search_only(services: Services, user: User, question: str, why: str) -> AsyncIterator[Message]:
    recorder = Recorder(user, question, "search", "none")
    yield "run", {"id": str(recorder.id), "recorded": False, "mode": "search"}
    toolbox = Toolbox(user, services.database, services.embedder)
    result = await toolbox.search(question)
    event = Event("end", "tool", "search", {"query": question, "as_of": None}, recorder.started)
    event.output, event.hits, event.duration_ms = result.for_trace, result.hits, recorder.latency_ms()
    recorder.add(event)
    yield "step_done", shown_event(event)
    final = Answer("search_only", notes=(why,) if result.hits else (why, FOUND_NOTHING))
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
                "current": hit.current,
                "snippet": hit.body[:220],
            }
            for hit in event.hits
        ],
    }
