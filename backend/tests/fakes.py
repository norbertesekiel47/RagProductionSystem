"""Stand-ins for the language model and the embeddings. Both are deterministic and never leave the process."""

from __future__ import annotations

import json
import re
import zlib
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from app.agent.answer import ANSWER_SCHEMA
from app.llm.model import Item, Reply, ToolCall
from app.llm.prices import Usage
from app.llm.vectors import Embedder, Vector

COST = Usage(100, 0, 20, Decimal("0.0001"))


@dataclass(frozen=True)
class Request:
    """What the code under test sent to the model."""

    instructions: str
    items: list[Item]
    tools: list[str]
    schema: Item | None

    @property
    def passages(self) -> list[dict[str, Any]]:
        """Every passage shown to the model so far, from tool results or from the plain prompt."""
        found: list[dict[str, Any]] = []
        for item in self.items:
            text = item.get("output") or item.get("content") or ""
            start = text.find('{"passages"')
            if start >= 0:
                found += json.loads(text[start:])["passages"]
        return found


Step = Reply | Exception | Callable[[Request], Reply]


class ScriptedModel:
    """Plays a script. The last step repeats, so a script of one search is a model that never finishes."""

    def __init__(self, *steps: Step, verdicts: Sequence[Step] | None = None) -> None:
        self._steps = list(steps)
        self._verdicts = list(verdicts or [approve])
        self.decisions: list[Request] = []
        self.checks: list[Request] = []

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
        request = Request(instructions, list(items), [tool["name"] for tool in tools], schema)
        is_check = schema is not None and schema is not ANSWER_SCHEMA
        script, seen = (self._verdicts, self.checks) if is_check else (self._steps, self.decisions)
        step = script[min(len(seen), len(script) - 1)]
        seen.append(request)
        assert _called(items) == _answered(items), "the provider refuses a request with an unanswered tool call"
        if isinstance(step, Exception):
            raise step
        return step if isinstance(step, Reply) else step(request)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise AssertionError("tests bring their own embedder")


def _called(items: Sequence[Item]) -> Counter[str]:
    return Counter(item["call_id"] for item in items if item.get("type") == "function_call")


def _answered(items: Sequence[Item]) -> Counter[str]:
    return Counter(item["call_id"] for item in items if item.get("type") == "function_call_output")


def calls(*wanted: tuple[str, dict[str, Any]], usage: Usage = COST) -> Reply:
    """A reply that calls these tools."""
    made = tuple(ToolCall(f"call-{n}-{name}", name, arguments) for n, (name, arguments) in enumerate(wanted))
    items = [
        {"type": "function_call", "call_id": c.call_id, "name": c.name, "arguments": json.dumps(c.arguments)}
        for c in made
    ]
    return Reply("", made, items, usage)


def searches(query: str, as_of: str | None = None, usage: Usage = COST) -> Reply:
    return calls(("search", {"query": query, "as_of": as_of}), usage=usage)


def sentence(text: str, *cited: tuple[str, str], calculation: str | None = None) -> dict[str, Any]:
    """One sentence as the model writes it. Each citation is (passage id, quote)."""
    return {
        "text": text,
        "citations": [{"passage_id": passage, "quote": quote} for passage, quote in cited],
        "calculation": calculation,
    }


def finishes(*sentences: dict[str, Any], found: bool = True) -> Reply:
    return calls(("finish", {"found": found, "sentences": list(sentences)}))


NOTHING_FOUND = finishes(found=False)


def cites(text: str, quote: str, calculation: str | None = None) -> Callable[[Request], Reply]:
    """Finish with one sentence, resting on whichever passage the model was shown that holds the quote."""

    def step(request: Request) -> Reply:
        holder = next(p["passage_id"] for p in request.passages if quote in p["text"])
        made = sentence(text, (holder, quote), calculation=calculation)
        if request.schema is ANSWER_SCHEMA:
            return says({"found": True, "sentences": [made]})
        return finishes(made)

    return step


def says(value: Any) -> Reply:
    """A reply in JSON, for a call that asked for a schema."""
    return Reply(value if isinstance(value, str) else json.dumps(value), (), [], COST)


def verdict(*supported: bool, answers: bool = True, missing: str = "") -> Reply:
    judged = [{"n": n, "supported": ok, "reason": "" if ok else "it says less"} for n, ok in enumerate(supported, 1)]
    return says({"sentences": judged, "answers_question": answers, "missing": missing})


def approve(request: Request) -> Reply:
    """A checker that agrees with everything."""
    evidence = json.loads(request.items[0]["content"])
    return verdict(*(True for _ in evidence["sentences"]))


class WordEmbedder(Embedder):
    """Texts that share words get close vectors."""

    def __init__(self) -> None:
        super().__init__(None, Path("no-such-file"))

    async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
        return [_vector(text) for text in texts]


class CorpusEmbedder(Embedder):
    """The bundled vectors. `stands_for` gives a made-up query the vector of a real passage."""

    def __init__(self) -> None:
        super().__init__(None)
        self.stands_for: dict[str, str] = {}

    async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
        return await super().embed([self.stands_for.get(text, text) for text in texts])


def _vector(text: str) -> Vector:
    vector = np.zeros(512, dtype=np.float32)
    for word in re.findall(r"\w+", text.lower()):
        vector[zlib.crc32(word.encode()) % 512] += 1
    vector[0] += 0.01  # never the zero vector, which has no direction
    scaled: Vector = vector / np.linalg.norm(vector)
    return scaled
