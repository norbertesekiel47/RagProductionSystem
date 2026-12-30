"""The client for the language model: what it sends, and what it refuses to pass on as a reply."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.llm.budget import NoLimit
from app.llm.model import ModelError, OpenAIModel, Reply


def model_that_gets(
    *output: Any, status: str = "completed", text: str = ""
) -> tuple[OpenAIModel, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    async def create(**request: Any) -> Any:
        sent.append(request)
        return SimpleNamespace(status=status, usage=None, output=list(output), output_text=text)

    model = OpenAIModel(NoLimit())
    model._client = SimpleNamespace(responses=SimpleNamespace(create=create))  # type: ignore[assignment]
    return model, sent


async def ask(model: OpenAIModel, **options: Any) -> Reply:
    return await model.respond(
        model="gpt-6-luna", instructions="Be brief.", items=[{"role": "user", "content": "Hi"}], **options
    )


def tool_call(arguments: str) -> Any:
    call = SimpleNamespace(type="function_call", call_id="c1", name="search", arguments=arguments)
    call.model_dump = lambda **_: {"type": "function_call", "call_id": "c1"}
    return call


async def test_a_tool_call_is_read_and_kept_for_the_next_turn() -> None:
    model, sent = model_that_gets(tool_call('{"query": "leave"}'))
    reply = await ask(model, tools=[{"type": "function", "name": "search"}])
    (call,) = reply.tool_calls
    assert (call.call_id, call.name, call.arguments) == ("c1", "search", {"query": "leave"})
    assert reply.items == [{"type": "function_call", "call_id": "c1"}]
    assert sent[0]["tool_choice"] == "required"
    assert sent[0]["store"] is False, "nothing is kept by the provider"


async def test_a_call_with_broken_arguments_is_a_model_error() -> None:
    model, _ = model_that_gets(tool_call('{"query": '))
    with pytest.raises(ModelError, match="broken arguments"):
        await ask(model)


@pytest.mark.parametrize("status", ["incomplete", "failed", "cancelled"])
async def test_a_reply_that_was_cut_short_is_a_model_error(status: str) -> None:
    model, _ = model_that_gets(status=status, text='{"answers_question": true')
    with pytest.raises(ModelError, match=status):
        await ask(model)


@pytest.mark.parametrize("text", ["", "yes", "[1]", '{"a": 1', "null"])
def test_only_a_json_object_is_a_parsed_reply(text: str) -> None:
    with pytest.raises(ModelError):
        Reply(text, (), []).parsed()
