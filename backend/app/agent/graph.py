"""The agent: one loop in which a model picks a tool, reads the result and picks again.

    decide -> act -> decide -> ... -> check -> done
                 ^______________________|   once, if the check finds a problem that can be fixed

It stops when it answers, or when it runs out of steps, tokens or time.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agent.answer import Answer, Sentence, draft_from
from app.agent.events import Event, step
from app.agent.prompts import agent_instructions
from app.agent.tools import FINISH, TOOLS, Toolbox
from app.agent.verify import verify
from app.core.settings import settings
from app.llm.model import Item, Model, ModelError, ToolCall
from app.llm.prices import Usage
from app.retrieval.search import Hit


@dataclass(frozen=True)
class Limits:
    steps: int = settings.agent_max_steps
    tokens: int = settings.agent_max_tokens
    seconds: float = settings.agent_max_seconds


@dataclass(frozen=True)
class Context:
    """What a run needs from outside. It is passed in, so a test can swap any part."""

    question: str
    toolbox: Toolbox
    model: Model
    answer_model: str = settings.answer_model
    effort: str = settings.answer_effort
    limits: Limits = field(default_factory=Limits)
    started: float = field(default_factory=time.monotonic)


class State(TypedDict):
    items: list[Item]
    passages: dict[str, Hit]
    calls: list[ToolCall]
    steps: int
    searches: int
    usage: Usage
    finish_id: str
    found: bool
    draft: tuple[Sentence, ...]
    repaired: bool
    answer: Answer | None


def _out_of_budget(state: State, context: Context) -> bool:
    """True when the next step has to be the last one. A fifth of the time is kept for finishing."""
    return (
        state["steps"] >= context.limits.steps
        or state["usage"].total_tokens >= context.limits.tokens
        or time.monotonic() - context.started >= 0.8 * context.limits.seconds
    )


async def decide(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    context = runtime.context
    last = _out_of_budget(state, context)
    async with step(runtime.stream_writer, "model", "decide", {"last_step": last}) as record:
        reply = await context.model.respond(
            model=context.answer_model,
            instructions=agent_instructions(),
            items=state["items"],
            tools=[FINISH] if last else TOOLS,
            effort=context.effort,
        )
        record.usage = reply.usage
        record.output = {"calls": [call.name for call in reply.tool_calls]}
    update: dict[str, Any] = {
        "items": [*state["items"], *reply.items],
        "usage": state["usage"] + reply.usage,
        "steps": state["steps"] + 1,
        "calls": [call for call in reply.tool_calls if call.name != "finish"],
        "finish_id": "",
    }
    finishes = [call for call in reply.tool_calls if call.name == "finish"]
    # The provider refuses the next request unless every call in this one was answered.
    for call in finishes[1:]:
        update["items"].append(_tool_output(call.call_id, '{"error": "only the first finish counts"}'))
    if finishes and not update["calls"]:
        try:
            update["found"], update["draft"] = draft_from(finishes[0].arguments)
        except (KeyError, TypeError) as error:
            raise ModelError("the reply did not fit the answer format") from error
        update["finish_id"] = finishes[0].call_id
    elif last:
        # Only `finish` was on offer. Another turn would go past the budget.
        update["answer"] = Answer("stopped")
    elif finishes:
        # It asked for more reading and answered at once. Let it read, then answer.
        update["items"].append(
            _tool_output(finishes[0].call_id, '{"error": "read the other results first, then finish"}')
        )
    return update


async def act(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    context = runtime.context

    async def run(call: ToolCall) -> tuple[Item, list[Hit]]:
        async with step(runtime.stream_writer, "tool", call.name, call.arguments) as record:
            result = await context.toolbox.run(call.name, call.arguments)
            record.output = result.for_trace
            record.hits = result.hits
        return _tool_output(call.call_id, result.output), result.hits

    done = await asyncio.gather(*(run(call) for call in state["calls"]))
    return {
        "items": [*state["items"], *(item for item, _ in done)],
        "passages": state["passages"] | {hit.chunk_id: hit for _, hits in done for hit in hits},
        "searches": state["searches"] + sum(call.name == "search" for call in state["calls"]),
        "calls": [],
    }


async def check(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    context = runtime.context
    can_repair = not state["repaired"] and not _out_of_budget(state, context)
    if not state["found"]:
        if state["searches"] < 2 and can_repair:
            return _send_back(state, ["Search once more with different words before you give up."])
        return {"answer": Answer("not_found")}
    async with step(runtime.stream_writer, "check", "verify", {"sentences": len(state["draft"])}) as record:
        answer, used = await verify(context.model, context.question, state["draft"], state["passages"])
        record.usage = used
        record.output = {
            "status": answer.status,
            "problems": [{"sentence": n, "problem": p} for n, s in enumerate(answer.sentences, 1) for p in s.problems],
            "notes": list(answer.notes),
        }
    usage = state["usage"] + used
    if answer.status == "unverified" and can_repair:
        problems = [f"Sentence {n}: {p}." for n, s in enumerate(answer.sentences, 1) for p in s.problems]
        return {**_send_back(state, [*problems, *answer.notes]), "usage": usage}
    return {"answer": answer, "usage": usage}


def _send_back(state: State, problems: list[str]) -> dict[str, Any]:
    message = str({"accepted": False, "problems": problems, "next": "Fix these, searching again if you need to."})
    # A turn without any tool call leaves no call to reply to.
    reply = _tool_output(state["finish_id"], message) if state["finish_id"] else {"role": "user", "content": message}
    return {
        "items": [*state["items"], reply],
        "repaired": True,
        "answer": None,
    }


def _tool_output(call_id: str, output: str) -> Item:
    return {"type": "function_call_output", "call_id": call_id, "output": output}


def _after_decide(state: State) -> str:
    if state["answer"] is not None:
        return END
    return "act" if state["calls"] else "check"


def _after_check(state: State) -> str:
    return END if state["answer"] is not None else "decide"


def _build() -> Any:
    graph = StateGraph(State, context_schema=Context)
    graph.add_node("decide", decide)
    graph.add_node("act", act)
    graph.add_node("check", check)
    graph.add_edge(START, "decide")
    graph.add_conditional_edges("decide", _after_decide, ["act", "check", END])
    graph.add_edge("act", "decide")
    graph.add_conditional_edges("check", _after_check, ["decide", END])
    return graph.compile()


_GRAPH = _build()


def first_state(question: str) -> State:
    return State(
        items=[{"role": "user", "content": question}],
        passages={},
        calls=[],
        steps=0,
        searches=0,
        usage=Usage(),
        finish_id="",
        found=False,
        draft=(),
        repaired=False,
        answer=None,
    )


async def run_agent(context: Context) -> AsyncIterator[Event | Answer]:
    """Yield each step as it happens, then the answer."""
    # Each round is at most three nodes, and there is one repair round.
    config = {"recursion_limit": 3 * (context.limits.steps + 4)}
    answer: Answer | None = None
    async for kind, value in _GRAPH.astream(
        first_state(context.question), config, context=context, stream_mode=["custom", "values"]
    ):
        if kind == "custom":
            yield value
        elif value.get("answer") is not None:
            answer = value["answer"]
    yield answer or Answer("stopped")
