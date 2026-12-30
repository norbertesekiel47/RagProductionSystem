"""The MCP server, used the way a client uses it: a real session over HTTP or stdio, as a real person."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
import uvicorn
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult

from app import cli
from app.api.documents import NOT_THERE
from app.core.session import issue, user_id_from
from app.core.settings import settings
from app.llm.budget import BudgetSpentError
from app.llm.model import Model, ModelError
from app.mcp_server import PART_CHARS, REFUSED, TOKEN_VARIABLE, http_app, split
from tests.databases import BACKEND
from tests.fakes import ScriptedModel, cites, searches
from tests.pages import page
from tests.world import World, ask

SALARY = "salary band for a senior engineer"
HIDDEN, MISSING = "salaries@2025-01-01", "no-such-page@2025-01-01"
LEAVE = "Every team member gets 25 days of paid annual leave each year"


@asynccontextmanager
async def serving(world: World, model: Model | None = None) -> AsyncIterator[str]:
    """The server on a free port, over real HTTP."""
    config = uvicorn.Config(http_app(world.services(model)), port=0, log_level="warning")
    server = uvicorn.Server(config)
    running = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 - uvicorn has no event for this
        await asyncio.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/mcp"
    server.should_exit = True
    await running


@asynccontextmanager
async def signed_in(url: str, person: str, mode: str = "auto") -> AsyncIterator[tuple[Client, httpx2.AsyncClient]]:
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {issue(person)}"}, timeout=30) as http,
        Client(streamable_http_client(url, http_client=http), mode=mode) as client,
    ):
        yield client, http


async def call(url: str, person: str, tool: str, arguments: dict[str, Any]) -> CallToolResult:
    async with signed_in(url, person) as (client, _):
        return await client.call_tool(tool, arguments)


def pages_in(result: CallToolResult) -> set[str]:
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return {passage["document_id"] for passage in result.structured_content["passages"]}


def message(result: CallToolResult) -> str:
    """The reason a tool gave, without the "Error executing tool ..." that the SDK puts before it."""
    assert result.is_error
    [block] = result.content
    assert block.type == "text"
    return block.text.partition(": ")[2]


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_two_people_get_different_results(small: World, no_limits: None, mode: str) -> None:
    async with serving(small) as url:
        found = {}
        for person in ("people_partner", "new_hire"):
            async with signed_in(url, person, mode) as (client, _):
                found[person] = pages_in(await client.call_tool("search", {"query": SALARY}))
    assert HIDDEN in found["people_partner"]
    assert HIDDEN not in found["new_hire"]


async def test_a_hidden_page_looks_exactly_like_a_missing_one(small: World, no_limits: None) -> None:
    async with serving(small) as url:
        hidden = await call(url, "new_hire", "read_page", {"document_id": HIDDEN})
        missing = await call(url, "new_hire", "read_page", {"document_id": MISSING})
        # Asking for a part must not give it away either: "this page has 1 part" would.
        hidden_part = await call(url, "new_hire", "read_page", {"document_id": HIDDEN, "part": 9})
        allowed = await call(url, "people_partner", "read_page", {"document_id": HIDDEN})
    assert hidden.model_dump() == missing.model_dump() == hidden_part.model_dump()
    assert message(hidden) == NOT_THERE
    assert allowed.structured_content is not None
    assert "95,000 to 130,000" in allowed.structured_content["text"]


async def test_the_person_is_read_from_every_request(small: World, no_limits: None) -> None:
    async with serving(small) as url, signed_in(url, "people_partner") as (client, http):
        assert HIDDEN in pages_in(await client.call_tool("search", {"query": SALARY}))
        http.headers["Authorization"] = f"Bearer {issue('new_hire')}"
        assert HIDDEN not in pages_in(await client.call_tool("search", {"query": SALARY}))


async def test_losing_a_group_works_at_once(small: World, no_limits: None) -> None:
    async with serving(small) as url, signed_in(url, "people_partner") as (client, _):
        small.sql("UPDATE users SET groups = '{everyone}' WHERE id = 'people_partner'")
        assert HIDDEN not in pages_in(await client.call_tool("search", {"query": SALARY}))


async def test_no_tool_takes_a_person(small: World) -> None:
    async with serving(small) as url, signed_in(url, "new_hire") as (client, _):
        tools = {tool.name: set(tool.input_schema["properties"]) for tool in (await client.list_tools()).tools}
    assert tools == {"search": {"query", "as_of"}, "read_page": {"document_id", "part"}, "ask": {"question"}}


async def test_http_refuses_a_missing_forged_or_expired_token(small: World) -> None:
    forged = issue("admin")[:-4] + "AAAA"
    expired = issue("admin", datetime.now(UTC) - timedelta(hours=settings.session_hours + 1))
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    async with serving(small) as url, httpx2.AsyncClient() as http:
        for header in (None, "", "Bearer", "Bearer nonsense", f"Bearer {forged}", f"Bearer {expired}", issue("admin")):
            reply = await http.post(url, json=body, headers={"Authorization": header} if header is not None else {})
            assert reply.status_code == 401, header
            assert reply.json() == {"error": REFUSED}


async def test_a_signed_token_for_nobody_is_refused(small: World) -> None:
    async with serving(small) as url:
        for tool, given in (("search", {"query": SALARY}), ("read_page", {"document_id": HIDDEN})):
            assert message(await call(url, "someone_who_left", tool, given)) == REFUSED


async def test_ask_returns_the_quotes_behind_a_verified_answer(small: World, no_limits: None) -> None:
    model = ScriptedModel(searches("paid annual leave"), cites("You get 25 days.", LEAVE))
    async with serving(small, model) as url:
        reply = (await call(url, "new_hire", "ask", {"question": "How much leave do I get?"})).structured_content
    assert reply is not None
    assert (reply["status"], reply["verified"]) == ("verified", True)
    [sentence] = reply["sentences"]
    assert sentence["text"] == "You get 25 days."
    assert [(q["quote"], q["document_id"]) for q in sentence["quotes"]] == [(LEAVE, "leave@2025-06-01")]
    assert small.sql("SELECT user_id, status FROM runs") == [("new_hire", "verified")]


async def test_ask_says_plainly_when_the_check_could_not_run(small: World, no_limits: None) -> None:
    model = ScriptedModel(
        searches("paid annual leave"), cites("You get 25 days.", LEAVE), verdicts=[ModelError("no reply")]
    )
    async with serving(small, model) as url:
        reply = (await call(url, "new_hire", "ask", {"question": "How much leave do I get?"})).structured_content
    assert reply is not None
    assert (reply["status"], reply["verified"]) == ("unverified", False)
    assert reply["meaning"].startswith("NOT VERIFIED")


async def test_ask_without_an_api_key_gives_passages_and_no_answer(small: World, no_limits: None) -> None:
    async with serving(small) as url:
        reply = (await call(url, "new_hire", "ask", {"question": SALARY})).structured_content
    assert reply is not None
    assert (reply["status"], reply["verified"], reply["sentences"]) == ("search_only", False, [])
    assert HIDDEN not in {passage["document_id"] for passage in reply["passages"]}


async def test_ask_reports_a_spent_budget(small: World, no_limits: None) -> None:
    async with serving(small, ScriptedModel(BudgetSpentError("spent"))) as url:
        assert "budget is used up" in message(await call(url, "new_hire", "ask", {"question": SALARY}))


async def test_the_web_app_and_mcp_share_one_limit(small: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "questions_per_minute", 1)
    async with small.client("new_hire") as web:
        await ask(web, SALARY)
    async with serving(small) as url:
        assert "a lot of questions" in message(await call(url, "new_hire", "search", {"query": SALARY}))
        assert "a lot of questions" in message(await call(url, "new_hire", "ask", {"question": SALARY}))


async def test_a_long_page_comes_in_parts_that_add_up(empty: World) -> None:
    body = "# Long\n\n" + "".join(f"Line {n} of a long page about leave.\n" for n in range(1_000))
    await empty.add(page("long", body))
    async with serving(empty) as url, signed_in(url, "new_hire") as (client, _):
        text, part, parts = "", 1, 1
        while part <= parts:
            reply = await client.call_tool("read_page", {"document_id": "long@2025-01-01", "part": part})
            assert reply.structured_content is not None
            text, parts, part = text + reply.structured_content["text"], reply.structured_content["parts"], part + 1
        past_the_end = await client.call_tool("read_page", {"document_id": "long@2025-01-01", "part": part})
    assert parts > 1
    assert text == body
    assert message(past_the_end) == f"This page has {parts} part(s)."


@pytest.mark.parametrize("text", ["", "a", "\n" * 25, "a" * 35, "ab\n" * 9, "a" * 10 + "\n" + "b" * 10])
def test_splitting_loses_nothing(text: str) -> None:
    parts = split(text, 10)
    assert "".join(parts) == text
    assert all(len(part) <= 10 for part in parts)
    assert PART_CHARS > 10


def over_stdio(world: World, token: str) -> StdioServerParameters:
    env = {**os.environ, "OWNER_DATABASE_URL": world.url, TOKEN_VARIABLE: token}
    return StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], env=env, cwd=BACKEND)


async def test_stdio_answers_as_the_person_in_the_environment(small: World, no_limits: None) -> None:
    found = {}
    for person in ("people_partner", "new_hire"):
        async with Client(over_stdio(small, issue(person))) as client:
            found[person] = pages_in(await client.call_tool("search", {"query": SALARY}))
    assert HIDDEN in found["people_partner"]
    assert HIDDEN not in found["new_hire"]


@pytest.mark.parametrize("token", ["", "nonsense"])
def test_stdio_does_not_start_without_a_valid_token(small: World, token: str) -> None:
    server = over_stdio(small, token)
    done = subprocess.run(  # noqa: S603 - our own interpreter and our own code
        [server.command, *server.args], env=server.env, cwd=BACKEND, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 1
    assert REFUSED in done.stderr


def test_the_token_command_prints_a_token_for_that_person(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["app.cli", "token", "finance_analyst"])
    cli.main()
    assert user_id_from(capsys.readouterr().out.strip()) == "finance_analyst"
