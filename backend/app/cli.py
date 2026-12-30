"""Command line: `python -m app.cli <command>`.

setup    create roles and tables, then load the bundled pages (safe to repeat)
embed    refresh the committed embeddings; needs an API key
search   show what one person finds for a query
ask      answer a question as one person, printing each step
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from app.agent.answer import Answer
from app.agent.events import Event
from app.agent.graph import Context, run_agent
from app.agent.plain import run_plain
from app.agent.tools import Toolbox
from app.core.bootstrap import migrate
from app.core.db import database
from app.core.seed import seed, seeded
from app.core.settings import settings
from app.core.users import DEMO_USERS, User
from app.llm.budget import NoLimit
from app.llm.model import Model, OpenAIModel
from app.llm.vectors import Embedder
from app.retrieval.rerank import CrossEncoder

PEOPLE = {user.id: user for user in DEMO_USERS}


def _model() -> Model | None:
    return OpenAIModel(NoLimit()) if settings.live else None


async def setup() -> None:
    migrate()
    if await seeded():
        print("The handbook pages are already loaded.")
        return
    passages, _ = await seed(Embedder(_model()))
    print(f"Loaded {passages:,} passages.")


async def embed() -> None:
    embedder = Embedder(_model())
    from app.core.seed import bundled_documents
    from app.ingest.chunk import split_page
    from app.ingest.store import embedding_text

    texts = [embedding_text(p) for d in bundled_documents() for p in split_page(d.title, d.body)]
    texts += question_texts()
    await embedder.embed(texts, remember=True)
    print(f"Stored {embedder.save(texts):,} embeddings.")


def question_texts() -> list[str]:
    import json

    from app.core.settings import ROOT

    path = ROOT / "evals" / "questions.jsonl"
    return [json.loads(line)["question"] for line in path.read_text().splitlines()] if path.exists() else []


async def ask(user: User, question: str, plain: bool, search_only: bool) -> None:
    await database.open()
    model = _model()
    toolbox = Toolbox(user, database, Embedder(model), CrossEncoder() if settings.rerank_enabled else None)
    if search_only:
        for hit in (await toolbox.search(question)).hits:
            print(f"{hit.score:7.3f} {hit.chunk_id} {hit.effective_from} {hit.heading}  {hit.ranks}")
            print("        ", hit.body[:160].replace("\n", " "))
        await database.close()
        return
    if model is None:
        sys.exit("Set OPENAI_API_KEY in .env to ask new questions.")
    context = Context(question, toolbox, model)
    total = 0.0
    async for event in (run_plain if plain else run_agent)(context):
        if isinstance(event, Event) and event.phase == "end":
            total += float(event.usage.cost_usd)
            print(
                f"  {event.duration_ms:6} ms  {event.kind:6}{event.name:18}{event.input} -> {str(event.output)[:220]}"
            )
        elif isinstance(event, Answer):
            print(f"\n[{event.status}] {event.text}   (${total:.5f})")
            for sentence in event.sentences:
                for citation in sentence.citations:
                    print(f"   - {citation.heading} ({citation.effective_from}): “{citation.quote}”")
                for problem in sentence.problems:
                    print(f"   ! {problem}")
            for note in event.notes:
                print("   note:", note)
    await database.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup")
    commands.add_parser("embed")
    for name in ("ask", "search"):
        command = commands.add_parser(name)
        command.add_argument("question")
        command.add_argument("--as", dest="person", choices=sorted(PEOPLE), default="new_hire")
        command.add_argument("--plain", action="store_true", help="one search instead of the agent")
    given = parser.parse_args()
    if given.command == "setup":
        asyncio.run(setup())
    elif given.command == "embed":
        asyncio.run(embed())
    else:
        asyncio.run(ask(PEOPLE[given.person], given.question, given.plain, given.command == "search"))


if __name__ == "__main__":
    main()
