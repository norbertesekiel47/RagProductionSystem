"""Ask the old system the evaluation questions, through its own /query and /retrieve routes.

Run it with the old checkout's Python, from the old checkout's `backend` folder:

    python run_old.py test old-gpt-4o-mini [--model gpt-6-luna] [--parallel 4]

It writes the same file format as `app.evals.run`, so both systems are scored by the same code.
The old system trusts whatever access levels the caller sends. Here it is sent the right ones, which
is the best case for it.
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
sys.path.insert(1, str(HERE.parent))

parser = argparse.ArgumentParser()
parser.add_argument("split")
parser.add_argument("name")
parser.add_argument("--model", default="gpt-4o-mini")
parser.add_argument("--parallel", type=int, default=4)
parser.add_argument("--limit", type=int, default=0)
given = parser.parse_args()
os.environ["GENERATION_MODEL"] = given.model
os.environ["JUDGE_SAMPLE_RATE"] = "0"

import httpx  # noqa: E402
import structlog  # noqa: E402

structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
logging.disable(logging.WARNING)

from app.db import async_session  # noqa: E402
from app.llm.openai_client import OpenAIClient  # noqa: E402
from app.main import app  # noqa: E402
from sqlalchemy import text  # noqa: E402
from validate import PERSONAS  # noqa: E402

calls: contextvars.ContextVar[list] = contextvars.ContextVar("calls")
_original = OpenAIClient.chat_completion


async def counted(self, *args, **kwargs):
    reply = await _original(self, *args, **kwargs)
    calls.get().append((reply.usage.prompt_tokens, reply.usage.completion_tokens))
    return reply


OpenAIClient.chat_completion = counted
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
    except Exception as problem:  # noqa: BLE001 - recorded, not hidden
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
    questions = questions[: given.limit or None]
    gate = asyncio.Semaphore(given.parallel)
    out = HERE.parent / "results" / "answers" / f"{given.name}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://old") as client:

        async def one(question: dict) -> dict:
            async with gate:
                answer = await asyncio.create_task(ask(client, question))
                print(f"{answer['seconds']:6.1f}s {answer['status']} {question['id']} {answer['error'] or ''}", flush=True)
                return answer

        answers = await asyncio.gather(*(one(question) for question in questions))
    out.write_text("".join(json.dumps(answer, ensure_ascii=False) + "\n" for answer in answers))


asyncio.run(main())
