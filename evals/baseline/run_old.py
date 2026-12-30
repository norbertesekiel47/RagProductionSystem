"""Ask the old system the evaluation questions, through its own /query and /retrieve routes.

Run it with the old checkout's Python, from the old checkout's `backend` folder:

    python run_old.py test old-gpt-4o-mini [--model gpt-6-luna] [--share 1/2]

Its searches block each other inside one process, so use `--share` in several processes to go faster.

It writes the same file format as `app.evals.run`, so both systems are scored by the same code.
Two things are set in its favour. It trusts whatever access levels the caller sends, so here it is sent
the right ones. And its agents give up after 15 or 20 seconds, which on a busy computer would turn right
answers into refusals, so here they get ten minutes.

Answers are saved as they come. Running it again carries on where it stopped.
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import json
import logging
import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
sys.path.insert(1, str(HERE.parent))

parser = argparse.ArgumentParser()
parser.add_argument("split")
parser.add_argument("name")
parser.add_argument("--model", default="gpt-4o-mini")
parser.add_argument("--parallel", type=int, default=1)
parser.add_argument("--limit", type=int, default=0)
parser.add_argument("--share", default="1/1", help="2/3 answers every third question, starting from the second")
given = parser.parse_args()
os.environ["GENERATION_MODEL"] = given.model
os.environ["JUDGE_SAMPLE_RATE"] = "0"

import httpx  # noqa: E402
import structlog  # noqa: E402

structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
logging.disable(logging.WARNING)

import app.agents.graph as old_graph  # noqa: E402
from app.db import async_session  # noqa: E402
from app.llm.openai_client import OpenAIClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from validate import PERSONAS  # noqa: E402

from app.main import app  # noqa: E402

calls: contextvars.ContextVar[list] = contextvars.ContextVar("calls")
_original = OpenAIClient.chat_completion


async def counted(self, *args, **kwargs):
    reply = await _original(self, *args, **kwargs)
    calls.get().append((reply.usage.prompt_tokens, reply.usage.completion_tokens))
    return reply


OpenAIClient.chat_completion = counted


def patient(work, timeout):
    return asyncio.wait_for(work, 600)


# The old graph calls `asyncio.wait_for` for both of its limits. Nothing else sees this copy of the module.
old_graph.asyncio = types.SimpleNamespace(**{**vars(asyncio), "wait_for": patient})
PRICE = {"gpt-4o-mini": (0.15, 0.60), "gpt-6-luna": (0.10, 0.50)}[given.model]


async def passages(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    async with async_session() as session:
        rows = await session.execute(
            text(
                "SELECT c.id::text, d.filename, c.text FROM chunks c JOIN documents d ON d.id = c.document_id "
                "WHERE c.id::text = ANY(:ids)"
            ),
            {"ids": ids},
        )
        found = {row[0]: {"file": row[1], "text": row[2]} for row in rows}
    return [found[item] for item in ids if item in found]


async def ask(client: httpx.AsyncClient, question: dict) -> dict:
    spent: list = []
    calls.set(spent)
    filters = {"access_levels": sorted(PERSONAS[question["persona"]])}
    started = time.monotonic()
    error, body = None, {}
    try:
        reply = await client.post("/query", json={"query": question["question"], "filters": filters}, timeout=240)
        body = reply.json()
        if reply.status_code != 200:
            error = f"HTTP {reply.status_code}: {str(body)[:200]}"
    except Exception as problem:  # recorded, not hidden
        error = f"{type(problem).__name__}: {problem}"
    seconds = time.monotonic() - started
    found = await client.post(
        "/retrieve", json={"query": question["question"], "top_k": 10, "filters": filters}, timeout=240
    )
    results = found.json().get("results", []) if found.status_code == 200 else []
    status = body.get("status")
    answer = body.get("answer") or body.get("clarification_question") or ""
    tokens_in, tokens_out = sum(c[0] for c in spent), sum(c[1] for c in spent)
    return {
        "id": question["id"],
        "status": status,
        "text": answer or body.get("refusal_reason") or "",
        "refused": status == "refused",
        "error": error,
        "retrieved": await passages([item.get("chunk_id") or item.get("id") for item in results]),
        "cited_passages": await passages([item["chunk_id"] for item in body.get("citations", [])]),
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "cost_usd": (tokens_in * PRICE[0] + tokens_out * PRICE[1]) / 1e6,
        "seconds": round(seconds, 3),
    }


async def main() -> None:
    lines = (HERE.parent / "questions.jsonl").read_text().splitlines()
    questions = [q for q in map(json.loads, lines) if given.split in ("all", q["split"])]
    share, shares = map(int, given.share.split("/"))
    questions = questions[share - 1 :: shares][: given.limit or None]
    gate = asyncio.Semaphore(given.parallel)
    out = HERE.parent / "results" / "answers" / f"{given.name}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    order = {question["id"]: n for n, question in enumerate(questions)}
    answers = [json.loads(line) for line in out.read_text().splitlines()] if out.exists() else []
    done = {answer["id"] for answer in answers}
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://old") as client:

        async def one(question: dict) -> None:
            async with gate:
                answer = await asyncio.create_task(ask(client, question))
                problem = answer["error"] or ""
                print(f"{answer['seconds']:6.1f}s {answer['status']} {question['id']} {problem}", flush=True)
                answers.append(answer)
                answers.sort(key=lambda item: order[item["id"]])
                out.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in answers))

        await asyncio.gather(*(one(question) for question in questions if question["id"] not in done))


asyncio.run(main())
