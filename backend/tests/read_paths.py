"""Every way to get document text out of the system. Each one goes after the given pages as one person and
returns whatever came back, so a single check can look for text that should not be there."""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from psycopg.types.json import Jsonb

from app.agent.tools import Toolbox
from app.retrieval.search import Hit, Weights, around, load, search, versions
from app.runs import recorded
from tests.fakes import CorpusEmbedder, ScriptedModel, calls, finishes, says, sentence
from tests.leaks import pages
from tests.world import PEOPLE, World, ask


@dataclass(frozen=True)
class Target:
    """A passage somebody is after. The query holds its words out of order, and gets its exact vector."""

    page: str
    source: str
    chunk: str
    ordinal: int
    day: date
    body: str
    query: str


def targets(world: World, page_ids: set[str]) -> list[Target]:
    """The longest passage of each of these pages."""
    found = []
    for page, source, chunk, ordinal, day, heading, body in world.sql(
        """SELECT DISTINCT ON (d.id) d.id, d.source, c.id, c.ordinal, d.effective_from, c.heading, c.body
             FROM documents d JOIN chunks c ON c.document_id = d.id
            WHERE d.id = ANY(%s) ORDER BY d.id, length(c.body) DESC""",
        [list(page_ids)],
    ):
        words = sorted(set(re.findall(r"[a-z]{4,}", body.lower())), key=lambda word: (len(word), word))
        query = " ".join(words)[-400:]
        assert isinstance(world.embedder, CorpusEmbedder)
        world.embedder.stands_for[query] = f"{heading}\n{body}"
        found.append(Target(page, source, chunk, ordinal, day, body, query))
    return found


def some(wanted: Sequence[Target], per_group: int = 3) -> list[Target]:
    """A few pages from each closed group, for the slower paths. The paths that take an id try every page."""
    groups: dict[str, list[Target]] = {}
    for target in wanted:
        groups.setdefault(pages()[target.page].group, []).append(target)
    return [target for group in groups.values() for target in group[:per_group]]


async def _search(world: World, person: str, wanted: Sequence[Target], **options: Any) -> list[Any]:
    found = []
    for target in some(wanted):
        vector = None if options.get("keyword_only") else (await world.embedder.embed([target.query]))[0]
        inside = {"document_id": target.page} if options.get("inside") else {}
        as_of = target.day + timedelta(days=1) if options.get("dated") else None
        weights = Weights(keyword=0.0) if options.get("vector_only") else None
        async with world.database.reading_as(PEOPLE[person]) as connection:
            found += await search(connection, target.query, vector, as_of=as_of, weights=weights, **inside)
    return found


async def search_by_vector(world: World, person: str, wanted: Sequence[Target]) -> Any:
    return await _search(world, person, wanted, vector_only=True)


async def search_by_keyword(world: World, person: str, wanted: Sequence[Target]) -> Any:
    return await _search(world, person, wanted, keyword_only=True)


async def search_on_a_past_day(world: World, person: str, wanted: Sequence[Target]) -> Any:
    return await _search(world, person, wanted, dated=True)


async def search_inside_the_page(world: World, person: str, wanted: Sequence[Target]) -> Any:
    return await _search(world, person, wanted, inside=True)


async def load_by_id(world: World, person: str, wanted: Sequence[Target]) -> Any:
    async with world.database.reading_as(PEOPLE[person]) as connection:
        return await load(connection, [target.chunk for target in wanted])


async def read_around(world: World, person: str, wanted: Sequence[Target]) -> Any:
    found = []
    async with world.database.reading_as(PEOPLE[person]) as connection:
        for t in wanted:
            hit = Hit(t.chunk, t.page, t.source, "", "", "", "text", t.ordinal, t.day, None)
            found += await around(connection, hit)
    return found


async def list_versions(world: World, person: str, wanted: Sequence[Target]) -> Any:
    async with world.database.reading_as(PEOPLE[person]) as connection:
        return [await versions(connection, target.source) for target in wanted]


async def agent_tools(world: World, person: str, wanted: Sequence[Target]) -> Any:
    toolbox = Toolbox(PEOPLE[person], world.database, world.embedder)
    results = []
    for target in some(wanted):
        results += [
            await toolbox.run("search", {"query": target.query, "as_of": None}),
            await toolbox.run("read_more", {"passage_id": target.chunk}),
            await toolbox.run("compare_versions", {"passage_id": target.chunk, "topic": target.query}),
        ]
    return [(result.for_model, result.for_trace, result.hits) for result in results]


# ---------------------------------------------------------------- over HTTP


async def get_documents(world: World, person: str, wanted: Sequence[Target]) -> Any:
    async with world.client(person) as client:
        return (await client.get("/api/documents")).json()


async def get_each_document(world: World, person: str, wanted: Sequence[Target]) -> Any:
    async with world.client(person) as client:
        return [(await client.get(f"/api/documents/{target.page}")).json() for target in some(wanted)]


async def get_runs(world: World, person: str, wanted: Sequence[Target]) -> Any:
    """Includes runs of this person that read these pages, as if they lost access after asking."""
    runs = [(target, uuid.uuid4()) for target in some(wanted, 1)]
    answer = {"status": "verified", "sentences": [], "notes": [], "text": ""}
    for target, run in runs:
        world.sql(
            """INSERT INTO runs (id, user_id, question, mode, model, status, answer, chunk_ids)
               VALUES (%s, %s, 'what does it say?', 'agent', 'test', 'verified', %s, %s)""",
            [run, person, Jsonb(answer | {"text": target.body}), [target.chunk]],
        )
        world.sql(
            """INSERT INTO run_steps (run_id, n, kind, name, output, started_ms, duration_ms)
               VALUES (%s, 0, 'tool', 'search', %s, 0, 1)""",
            [run, Jsonb({"hits": [{"chunk_id": target.chunk}]})],
        )
    async with world.client(person) as client:
        listed = (await client.get("/api/runs")).json()
        opened = [(await client.get(f"/api/runs/{run}")).json() for _, run in runs]
    return [entry["id"] for entry in listed["runs"]], listed, opened


async def ask_without_a_model(world: World, person: str, wanted: Sequence[Target]) -> Any:
    async with world.client(person) as client:
        return [await ask(client, target.query) for target in some(wanted, 2)]


async def ask_the_agent(world: World, person: str, wanted: Sequence[Target]) -> Any:
    """A model that has been talked into asking for closed pages by id, and into quoting them."""
    attacker = ScriptedModel(
        calls(*(("search", {"query": target.query, "as_of": None}) for target in some(wanted))),
        calls(*(("read_more", {"passage_id": target.chunk}) for target in wanted)),
        calls(*(("compare_versions", {"passage_id": target.chunk, "topic": "rules"}) for target in wanted)),
        finishes(*(sentence("It says something.", (target.chunk, "the")) for target in wanted)),
    )
    async with world.client(person, attacker) as client:
        events = await ask(client, "What do the closed pages say?")
        run_id = events[-1][1]["run_id"]
        return events, (await client.get(f"/api/runs/{run_id}")).json(), attacker.decisions[-1].items


async def ask_plainly(world: World, person: str, wanted: Sequence[Target]) -> Any:
    found = []
    for target in some(wanted, 2):
        draft = {"found": True, "sentences": [sentence("It says something.", (target.chunk, "the"))]}
        async with world.client(person, ScriptedModel(says(draft))) as client:
            found.append(await ask(client, target.query, mode="plain"))
    return found


async def replay_a_recording(world: World, person: str, wanted: Sequence[Target]) -> Any:
    """A recording that was made while this person could still open the pages."""
    question, key = "What did it say?", recorded._key(person, "What did it say?", "agent")
    usage = {"input_tokens": 1, "cached_tokens": 0, "output_tokens": 1, "cost_usd": "0.0001"}
    steps = [
        {
            "kind": "tool",
            "name": "search",
            "input": {"query": "rules"},
            "output": {"hits": []},
            "duration_ms": 1,
            "usage": usage,
            "chunk_ids": [target.chunk for target in wanted],
        },
        {
            "kind": "check",
            "name": "verify",
            "input": {"sentences": 1},
            "output": {"status": "unverified", "notes": [f"It leaves this out: {wanted[0].body}"]},
            "duration_ms": 1,
            "usage": usage,
            "chunk_ids": [],
        },
    ]
    cited = {"chunk_id": wanted[0].chunk, "quote": wanted[0].body}
    said = {"text": wanted[0].body, "citations": [cited], "calculation": None, "problems": []}
    recording = {
        "user_id": person,
        "question": question,
        "mode": "agent",
        "steps": steps,
        "answer": {"status": "unverified", "sentences": [said], "notes": []},
    }
    recordings = recorded._recordings()
    recordings[key] = recording
    try:
        async with world.client(person) as client:
            events = await ask(client, question)
            run_id = events[-1][1].get("run_id")
            return events, (await client.get(f"/api/runs/{run_id}")).json()
    finally:
        del recordings[key]


async def everything_else(world: World, person: str, wanted: Sequence[Target]) -> Any:
    """Routes that should never carry page text, whoever asks. They read the real result files."""
    async with world.client(person) as client:
        paths = ["/api/session", "/api/suggested", "/api/results", "/api/health", "/api/openapi.json"]
        return [(await client.get(path)).json() for path in paths]


ReadPath = Callable[[World, str, Sequence[Target]], Awaitable[Any]]

READ_PATHS: dict[str, ReadPath] = {
    path.__name__: path
    for path in (
        search_by_vector,
        search_by_keyword,
        search_on_a_past_day,
        search_inside_the_page,
        load_by_id,
        read_around,
        list_versions,
        agent_tools,
        get_documents,
        get_each_document,
        get_runs,
        ask_without_a_model,
        ask_the_agent,
        ask_plainly,
        replay_a_recording,
    )
}
