"""The one place that talks to a language model. Everything else depends on the `Model` protocol."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import AsyncOpenAI, OpenAIError, Timeout

from app.core.settings import settings
from app.llm.budget import Budget
from app.llm.prices import Usage, usage

Item = dict[str, Any]


class ModelError(RuntimeError):
    """The model did not give a usable reply. Callers must treat this as "not checked", never as "passed"."""


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: tuple[ToolCall, ...]
    items: list[Item]
    usage: Usage = field(default_factory=Usage)

    def parsed(self) -> dict[str, Any]:
        """The reply as the JSON object the caller's schema asked for."""
        try:
            value = json.loads(self.text)
        except json.JSONDecodeError as error:
            raise ModelError("the reply was not valid JSON") from error
        if not isinstance(value, dict):
            raise ModelError("the reply was not a JSON object")
        return value


class Model(Protocol):
    async def respond(
        self,
        *,
        model: str,
        instructions: str,
        items: Sequence[Item],
        tools: Sequence[Item] = (),
        schema: Item | None = None,
        effort: str | None = None,
        max_output_tokens: int = 6_000,
    ) -> Reply: ...

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def supports_effort(model: str) -> bool:
    return not model.startswith(("gpt-4", "gpt-3"))


class OpenAIModel:
    """OpenAI's Responses API, stateless: nothing is stored on their side, history is sent each turn.

    Every call first reserves the most it could cost from the day's budget, then settles the real cost.
    """

    def __init__(self, budget: Budget) -> None:
        # One stuck connection must not use up a question's whole minute, so a call gives up early and tries again.
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value() or "none",
            timeout=Timeout(settings.model_call_seconds, connect=5),
            max_retries=2,
        )
        self._budget = budget

    async def respond(
        self,
        *,
        model: str,
        instructions: str,
        items: Sequence[Item],
        tools: Sequence[Item] = (),
        schema: Item | None = None,
        effort: str | None = None,
        max_output_tokens: int = 6_000,
    ) -> Reply:
        request: dict[str, Any] = {
            "model": model,
            "instructions": instructions,
            "input": list(items),
            "store": False,
            "max_output_tokens": max_output_tokens,
        }
        if tools:
            request |= {"tools": list(tools), "tool_choice": "required", "parallel_tool_calls": True}
        if schema is not None:
            request["text"] = {"format": {"type": "json_schema", "name": "reply", "strict": True, "schema": schema}}
        if supports_effort(model):
            request["reasoning"] = {"effort": effort or "low"}
        else:
            request["temperature"] = 0

        size = len(json.dumps(request["input"])) + len(instructions) + len(json.dumps(request.get("tools", [])))
        worst = usage(model, size // 3, 0, max_output_tokens)
        async with self._budget.reserve(worst.cost_usd) as reservation:
            try:
                response = await self._client.responses.create(**request)
            except OpenAIError as error:
                raise ModelError(f"{type(error).__name__} from the model provider") from error
            spent = Usage()
            if response.usage is not None:
                cached = response.usage.input_tokens_details.cached_tokens if response.usage.input_tokens_details else 0
                spent = usage(model, response.usage.input_tokens, cached, response.usage.output_tokens)
            reservation.settle(spent.cost_usd)
        if response.status != "completed":
            raise ModelError(f"the model stopped early ({response.status})")

        calls = []
        for item in response.output:
            if item.type == "function_call":
                try:
                    arguments = json.loads(item.arguments)
                except json.JSONDecodeError as error:
                    raise ModelError("a tool call had broken arguments") from error
                calls.append(ToolCall(item.call_id, item.name, arguments))
        history = [item.model_dump(exclude_none=True, exclude={"status"}) for item in response.output]
        return Reply(response.output_text, tuple(calls), history, spent)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), 128):
            batch = list(texts[start : start + 128])
            worst = usage(settings.embedding_model, sum(len(text) for text in batch) // 3, 0, 0)
            async with self._budget.reserve(worst.cost_usd) as reservation:
                try:
                    response = await self._client.embeddings.create(
                        model=settings.embedding_model, input=batch, dimensions=settings.embedding_dimensions
                    )
                except OpenAIError as error:
                    raise ModelError(f"{type(error).__name__} from the model provider") from error
                reservation.settle(usage(settings.embedding_model, response.usage.total_tokens, 0, 0).cost_usd)
            out.extend(item.embedding for item in response.data)
        return out
