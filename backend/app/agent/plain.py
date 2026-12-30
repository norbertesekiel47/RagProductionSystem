"""The simple alternative: one search, one answer, the same check. The evaluation runs the agent against
this, because a loop is only worth its cost if it beats a single pass."""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.agent.answer import ANSWER_SCHEMA, Answer, draft_from
from app.agent.events import Event, step
from app.agent.graph import Context
from app.agent.prompts import plain_instructions
from app.agent.verify import verify
from app.llm.model import ModelError

PASSAGES = 8


async def run_plain(context: Context) -> AsyncIterator[Event | Answer]:
    events: list[Event] = []

    async with step(events.append, "tool", "search", {"query": context.question, "as_of": None}) as record:
        yield events.pop()
        result = await context.toolbox.search(context.question, limit=PASSAGES)
        record.output, record.hits = result.for_trace, result.hits
    yield events.pop()

    async with step(events.append, "model", "answer", {}) as record:
        yield events.pop()
        content = f"Question: {context.question}\n\nPassages:\n{result.output}"
        reply = await context.model.respond(
            model=context.answer_model,
            instructions=plain_instructions(),
            items=[{"role": "user", "content": content}],
            schema=ANSWER_SCHEMA,
            effort=context.effort,
        )
        record.usage = reply.usage
    yield events.pop()

    try:
        found, draft = draft_from(reply.parsed())
    except (KeyError, TypeError) as error:
        raise ModelError("the reply did not fit the answer format") from error
    if not found:
        yield Answer("not_found")
        return
    async with step(events.append, "check", "verify", {"sentences": len(draft)}) as record:
        yield events.pop()
        answer, used = await verify(context.model, context.question, draft, {h.chunk_id: h for h in result.hits})
        record.usage = used
        record.output = {"status": answer.status, "notes": list(answer.notes)}
    yield events.pop()
    yield answer
