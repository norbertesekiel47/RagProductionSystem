"""The tools the agent may call. Each one reads the database as the person asking, so a tool can never
return a passage that person may not open. There is no tool that runs SQL."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.agent.answer import ANSWER_SCHEMA
from app.agent.calculator import ExpressionError, calculate, shown
from app.core.db import Database
from app.core.users import User
from app.llm.model import Item, ModelError
from app.llm.vectors import Embedder, Vector
from app.retrieval.rerank import Reranker
from app.retrieval.search import Hit, Stages, around, load, search, versions

PASSAGES_PER_SEARCH = 6


def _tool(name: str, description: str, properties: dict[str, Any]) -> Item:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "required": list(properties),
            "properties": properties,
        },
    }


FINISH = {
    **_tool("finish", "Give the answer, or say that the documents do not have it.", {}),
    "parameters": ANSWER_SCHEMA,
}

TOOLS: list[Item] = [
    _tool(
        "search",
        "Find passages in the company's documents. Use the words a policy would use. One topic per search.",
        {
            "query": {"type": "string"},
            "as_of": {
                "type": ["string", "null"],
                "description": "A date, YYYY-MM-DD, to read the rules that applied on that day. null for today's rules.",
            },
        },
    ),
    _tool(
        "read_more",
        "Read the passages just before and after one you found, when it is cut off or its table or list goes on.",
        {"passage_id": {"type": "string"}},
    ),
    _tool(
        "compare_versions",
        "See what every version of one page says about a topic. Use it when the question is about a change over time.",
        {
            "passage_id": {"type": "string", "description": "Any passage from the page."},
            "topic": {"type": "string"},
        },
    ),
    _tool("calculate", "Work out a sum with + - * / and brackets.", {"expression": {"type": "string"}}),
    FINISH,
]


@dataclass
class ToolResult:
    """What the model reads, what the trace keeps (ids and numbers, never text), and the passages behind it."""

    for_model: dict[str, Any]
    for_trace: dict[str, Any]
    hits: list[Hit] = field(default_factory=list)

    @property
    def output(self) -> str:
        return json.dumps(self.for_model, ensure_ascii=False)


@dataclass(frozen=True)
class Toolbox:
    user: User
    database: Database
    embedder: Embedder
    reranker: Reranker | None
    stages: Stages = field(default_factory=Stages)

    async def run(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Run one tool. A mistake in the arguments goes back to the model as a message it can act on."""
        try:
            if name == "search":
                return await self.search(str(arguments["query"]), arguments.get("as_of"))
            if name == "read_more":
                return await self._read_more(str(arguments["passage_id"]))
            if name == "compare_versions":
                return await self._compare(str(arguments["passage_id"]), str(arguments["topic"]))
            if name == "calculate":
                result = shown(calculate(str(arguments["expression"])))
                return ToolResult({"result": result}, {"result": result})
        except (ExpressionError, KeyError, ValueError) as error:
            return _problem(str(error))
        return _problem(f"there is no tool called {name}")

    async def search(self, query: str, as_of: str | None = None, limit: int = PASSAGES_PER_SEARCH) -> ToolResult:
        day = date.fromisoformat(as_of) if as_of else None
        vector = await self._vector(query)
        async with self.database.reading_as(self.user) as connection:
            hits = await search(
                connection, query, vector, limit=limit, as_of=day, stages=self.stages, reranker=self.reranker
            )
        return _passages(hits)

    async def _read_more(self, passage_id: str) -> ToolResult:
        async with self.database.reading_as(self.user) as connection:
            found = await load(connection, [passage_id])
            if passage_id not in found:
                return _problem("there is no such passage")
            return _passages(await around(connection, found[passage_id]))

    async def _compare(self, passage_id: str, topic: str) -> ToolResult:
        vector = await self._vector(topic)
        async with self.database.reading_as(self.user) as connection:
            found = await load(connection, [passage_id])
            if passage_id not in found:
                return _problem("there is no such passage")
            pages = await versions(connection, found[passage_id].source)
            hits: list[Hit] = []
            for page in pages:
                hits += await search(
                    connection,
                    topic,
                    vector,
                    limit=3,
                    document_id=page["id"],
                    stages=self.stages,
                    reranker=self.reranker,
                )
        result = _passages(hits)
        result.for_model["versions"] = [_period(page["effective_from"], page["effective_to"]) for page in pages]
        result.for_trace["versions"] = len(pages)
        return result

    async def _vector(self, text: str) -> Vector | None:
        """None when embeddings are out of reach. Search then goes on with keywords alone."""
        try:
            return (await self.embedder.embed([text]))[0]
        except ModelError:
            return None


def _problem(message: str) -> ToolResult:
    return ToolResult({"error": message}, {"error": message})


def _period(start: date, end: date | None) -> str:
    return f"{start.isoformat()} to {end.isoformat() if end else 'now'}"


def _passages(hits: list[Hit]) -> ToolResult:
    return ToolResult(
        {
            "passages": [
                {
                    "passage_id": hit.chunk_id,
                    "section": hit.heading,
                    "in_force": _period(hit.effective_from, hit.effective_to),
                    "text": hit.body,
                }
                for hit in hits
            ]
        },
        {"hits": [{"chunk_id": hit.chunk_id, "score": round(hit.score, 4), "ranks": hit.ranks} for hit in hits]},
        hits,
    )
