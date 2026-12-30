"""The shape of the API: who gets in, what errors look like, and the order of the event stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import uvicorn

from app.agent import answer as answers
from app.api import results
from app.core.session import COOKIE
from app.core.settings import settings
from app.llm.budget import DailyBudget
from app.llm.model import ModelError, OpenAIModel
from app.llm.vectors import Embedder
from app.main import app
from app.runs import answer as runs_answer
from tests.fakes import NOTHING_FOUND, ScriptedModel, cites, searches
from tests.world import World, ask

QUESTION = "How much leave do I get?"
NEW_PAGE = {"title": "Mine", "source": "mine", "groups": ["everyone"], "effective_from": "2026-01-01", "body": "text"}


async def test_health_works_without_signing_in(small: World) -> None:
    async with small.client() as client:
        assert (await client.get("/api/health")).json() == {"ok": True, "live": False}
    async with small.client(model=ScriptedModel(NOTHING_FOUND)) as client:
        assert (await client.get("/api/health")).json() == {"ok": True, "live": True}


async def test_the_session_route_lists_the_people_to_choose_from(small: World) -> None:
    async with small.client() as client:
        shown = (await client.get("/api/session")).json()
    assert shown["user"] is None
    assert [person["name"] for person in shown["people"]] == ["Noor", "Sam", "Ines", "Seo", "Paz", "Fen", "Ada"]
    assert {group["name"]: group["pages"] for group in shown["library"]} == {
        "everyone": 2, "people": 1, "finance": 1, "engineering": 1,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/documents"),
        ("GET", "/api/documents/leave@2025-06-01"),
        ("POST", "/api/documents"),
        ("DELETE", "/api/documents/leave@2025-06-01"),
        ("GET", "/api/runs"),
        ("GET", "/api/runs/00000000-0000-0000-0000-000000000000"),
        ("POST", "/api/ask"),
        ("GET", "/api/suggested"),
        ("GET", "/api/jobs"),
        ("GET", "/api/results"),
        ("GET", "/api/results/questions"),
    ],
)
async def test_everything_else_needs_a_person(small: World, method: str, path: str) -> None:
    async with small.client() as client:
        response = await client.request(method, path, json=NEW_PAGE | {"question": QUESTION})
    assert (response.status_code, response.json()) == (401, {"error": "Sign in first."})


@pytest.mark.parametrize(
    ("path", "body", "says"),
    [
        ("/api/ask", {"question": "ab"}, "question"),
        ("/api/ask", {"question": "x" * 501}, "question"),
        ("/api/ask", {"question": "   "}, "question"),
        ("/api/ask", {"question": QUESTION, "mode": "sql"}, "mode"),
        ("/api/ask", {}, "question"),
        ("/api/session", {}, "user_id"),
        ("/api/documents", NEW_PAGE | {"groups": []}, "groups"),
        ("/api/documents", NEW_PAGE | {"groups": ["wizards"]}, "groups"),
        ("/api/documents", NEW_PAGE | {"source": "Bad Name"}, "source"),
        ("/api/documents", NEW_PAGE | {"effective_from": "soon"}, "effective_from"),
        ("/api/documents", NEW_PAGE | {"body": "x" * 200_001}, "body"),
        ("/api/documents", NEW_PAGE | {"body": "a\x00b"}, "character"),
        ("/api/session", {"user_id": "a\x00b"}, "character"),
    ],
)
async def test_a_bad_request_gets_one_readable_error(
    small: World, no_limits: None, path: str, body: dict[str, Any], says: str
) -> None:
    async with small.client("admin", ScriptedModel()) as client:
        response = await client.post(path, json=body)
    assert response.status_code == 422, response.text
    assert response.json().keys() == {"error"}
    assert says in response.json()["error"]
    assert small.sql("SELECT count(*) FROM jobs") == [(0,)]


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/api/nope", 404),
        ("PUT", "/api/documents", 405),
        ("GET", "/api/documents/no-such-page", 404),
        ("GET", "/api/documents/%00", 422),
        ("GET", "/api/runs/not-an-id", 404),
        ("POST", "/api/ask", 422),
    ],
)
async def test_every_error_has_the_same_shape(small: World, method: str, path: str, status: int) -> None:
    async with small.client("new_hire") as client:
        response = await client.request(method, path, content=b"{not json" if method == "POST" else None)
    assert response.status_code == status
    assert response.json().keys() == {"error"}


async def test_a_public_demo_takes_no_pages(small: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "public_demo", True)
    async with small.client("admin") as client:
        response = await client.post("/api/documents", json=NEW_PAGE)
        removal = await client.delete("/api/documents/leave@2025-06-01")
    assert (response.status_code, response.json()) == (403, {"error": "Adding pages is turned off in the public demo."})
    assert (removal.status_code, removal.json()) == (403, {"error": "Removing pages is turned off in the public demo."})


async def test_without_an_api_key_a_page_is_refused_with_the_reason(small: World) -> None:
    """The worker needs vectors for new text. Taking the page would only end in a failed job."""
    async with small.client("admin") as client:
        response = await client.post("/api/documents", json=NEW_PAGE)
        assert (await client.get("/api/jobs")).json() == {"jobs": []}
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["error"]


async def test_no_reply_may_be_kept_by_a_cache(small: World) -> None:
    async with small.client("new_hire", ScriptedModel(NOTHING_FOUND)) as client:
        assert (await client.get("/api/documents")).headers["cache-control"] == "no-store"
        stream = await client.post("/api/ask", json={"question": QUESTION})
        assert "no-cache" in stream.headers["cache-control"]


async def test_results_are_empty_until_the_evaluation_has_run(
    small: World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(results, "RESULTS", tmp_path)
    async with small.client("admin") as client:
        assert set((await client.get("/api/results")).json().values()) == {None}
        assert (await client.get("/api/results/questions")).json() == {"questions": []}


# ---------------------------------------------------------------- the event stream


async def test_events_come_in_order_and_end_with_the_answer(small: World) -> None:
    model = ScriptedModel(searches("annual leave"), cites("You get 25 days.", "25 days of paid annual leave"))
    async with small.client("new_hire", model) as client:
        events = await ask(client, QUESTION)
    names = [name for name, _ in events]
    assert names == ["run", *["step", "step_done"] * 4, "answer"]
    steps = [data["name"] for name, data in events if name == "step"]
    assert steps == [data["name"] for name, data in events if name == "step_done"] == [
        "decide", "search", "decide", "verify",
    ]  # fmt: skip
    assert events[0][1]["recorded"] is False
    assert events[-1][1]["run_id"] == events[0][1]["id"]
    assert events[-1][1]["totals"]["cost_usd"] == pytest.approx(0.0003)


async def test_without_an_api_key_the_closest_passages_are_shown_and_nothing_is_written(small: World) -> None:
    async with small.client("new_hire") as client:
        events = await ask(client, "How many days of annual leave?")
    assert [name for name, _ in events] == ["run", "step_done", "answer"]
    assert "25 days" in events[1][1]["hits"][0]["snippet"]
    assert (events[-1][1]["status"], events[-1][1]["text"]) == ("search_only", answers.SEARCH_ONLY)
    assert events[-1][1]["notes"] == [runs_answer.NO_KEY]


async def test_without_an_api_key_an_empty_search_says_so(small: World) -> None:
    keyless = replace(small, embedder=Embedder(None))  # Without a key a new question has no vector, only its words.
    async with keyless.client("new_hire") as client:
        events = await ask(client, "zzqx")
    assert events[-1][1]["notes"] == [runs_answer.NO_KEY, runs_answer.FOUND_NOTHING]


@pytest.mark.parametrize("failure", [ModelError("timed out at 10.0.0.7"), RuntimeError("password=hunter2")])
async def test_a_failure_ends_the_stream_with_a_plain_message(small: World, failure: Exception) -> None:
    async with small.client("new_hire", ScriptedModel(failure)) as client:
        events = await ask(client, QUESTION)
    name, data = events[-1]
    assert name == "error"
    assert data.keys() == {"message"}
    assert "try again" in data["message"]
    assert not any(secret in json.dumps(events) for secret in ("hunter2", "10.0.0.7"))


async def test_a_run_whose_model_failed_is_kept_with_its_steps(small: World) -> None:
    async with small.client("new_hire", ScriptedModel(searches("annual leave"), ModelError("timed out"))) as client:
        await ask(client, QUESTION)
        (listed,) = (await client.get("/api/runs")).json()["runs"]
        run = (await client.get(f"/api/runs/{listed['id']}")).json()
    assert (run["status"], run["answer"]["text"]) == ("cut_off", answers.CUT_OFF)
    assert run["answer"]["notes"] == [runs_answer.PROBLEMS[ModelError]]
    assert [step["name"] for step in run["steps"]][:2] == ["decide", "search"]


async def test_nothing_found_says_the_same_for_a_closed_page_and_for_no_page(small: World) -> None:
    said = []
    for question in ("What is the senior engineer salary band?", "What is the airspeed of a swallow?"):
        model = ScriptedModel(searches(question), searches(f"{question} again"), NOTHING_FOUND)
        async with small.client("new_hire", model) as client:
            final = (await ask(client, question))[-1][1]
            said.append({key: final[key] for key in ("status", "text", "sentences", "notes")})
    assert said[0] == said[1]
    assert said[0]["text"] == answers.NOT_FOUND


@asynccontextmanager
async def real_server() -> AsyncIterator[tuple[str, uvicorn.Server]]:
    """The app behind a real socket, so a client can really hang up."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, lifespan="off", log_level="error"))
    running = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 - uvicorn offers a flag and no event
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}", server
    finally:
        server.should_exit = True
        await running


class SlowProvider:
    """Stands where OpenAI's client is. A call waits until the test lets it end, then asks for one more search."""

    def __init__(self) -> None:
        self.calls = 0
        self.sent, self.let_go, self.ended = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.responses = self

    async def create(self, **request: Any) -> Any:
        self.calls += 1
        self.sent.set()
        try:
            await self.let_go.wait()
        finally:
            self.ended.set()
        search = SimpleNamespace(type="function_call", call_id="1", name="search", arguments='{"query": "leave"}')
        search.model_dump = lambda **_: {"type": "function_call", "call_id": "1", "name": "search", "arguments": "{}"}
        return SimpleNamespace(status="completed", usage=None, output=[search], output_text="")


async def leave_during_the_first_call(world: World, mode: str) -> SlowProvider:
    """Returns once the server has finished with the request."""
    provider = SlowProvider()
    model = OpenAIModel(DailyBudget(world.database.pool, settings.daily_budget_usd))
    model._client = provider  # type: ignore[assignment]
    async with world.client("new_hire", model) as signed_in, real_server() as (url, server):
        headers = {"Authorization": f"Bearer {signed_in.cookies[COOKIE]}"}
        async with (
            httpx.AsyncClient(base_url=url, headers=headers) as visitor,
            visitor.stream("POST", "/api/ask", json={"question": QUESTION, "mode": mode}) as response,
        ):
            assert response.status_code == 200
            await asyncio.wait_for(provider.sent.wait(), 10)
        async with asyncio.timeout(10):
            while server.server_state.tasks:  # noqa: ASYNC110 - uvicorn keeps a set of requests and no event
                await asyncio.sleep(0.01)
    return provider


@pytest.mark.parametrize("mode", ["agent", "plain"])
async def test_after_the_visitor_leaves_no_new_call_is_made_and_the_money_is_released(small: World, mode: str) -> None:
    provider = await leave_during_the_first_call(small, mode)
    provider.let_go.set()
    async with asyncio.timeout(10):
        while small.sql("SELECT reserved_usd FROM spend") != [(0,)]:  # noqa: ASYNC110 - a row sends no event
            await asyncio.sleep(0.02)
    await asyncio.sleep(0.2)
    assert provider.calls == 1
    assert small.sql("SELECT status, question, answer->'notes'->>0 FROM runs") == [
        ("cut_off", QUESTION, runs_answer.LEFT)
    ]


UNCUT = "LangGraph's own clean-up is cancelled too, so the call in flight runs to its end and is paid for"


@pytest.mark.parametrize(
    "mode", ["plain", pytest.param("agent", marks=pytest.mark.xfail(strict=True, raises=TimeoutError, reason=UNCUT))]
)
async def test_when_the_visitor_leaves_the_call_in_flight_is_cut_off(small: World, mode: str) -> None:
    provider = await leave_during_the_first_call(small, mode)
    try:
        await asyncio.wait_for(provider.ended.wait(), 1)
    finally:
        provider.let_go.set()
        await provider.ended.wait()
