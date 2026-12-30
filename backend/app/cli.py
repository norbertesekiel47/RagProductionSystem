"""Command line: `python -m app.cli <command>`.

setup    create roles and tables, then load the bundled pages (safe to repeat)
embed    refresh the committed embeddings; needs an API key
search   show what one person finds for a query
ask      answer a question as one person, printing each step
token    print a session token for one demo person, for the MCP server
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
from app.core.seed import bundled_documents, seed, seeded
from app.core.session import issue
from app.core.settings import settings
from app.core.users import DEMO_USERS, User
from app.evals.dataset import load_questions
from app.evals.probes import in_a_sentence, pick_rare_terms
from app.ingest.chunk import split_page
from app.ingest.store import embedding_text
from app.llm.budget import NoLimit
from app.llm.model import Model, OpenAIModel
from app.llm.vectors import Embedder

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
    """Everything the tests and the retrieval gate search for, so that they need no API key."""
    embedder = Embedder(_model())
    pages = bundled_documents()
    newest = {page.source: page for page in sorted(pages, key=lambda page: page.effective_from)}
    current = [passage for page in newest.values() for passage in split_page(page.title, page.body)]
    rows = [{"id": str(n), "heading": p.heading, "body": p.body} for n, p in enumerate(current)]
    texts = [embedding_text(p) for d in pages for p in split_page(d.title, d.body)]
    texts += [question.question for question in load_questions()]
    texts += [in_a_sentence(term) for term in pick_rare_terms(rows)]
    await embedder.embed(texts, remember=True)
    print(f"Stored {embedder.save(texts):,} embeddings.")


async def ask(user: User, question: str, plain: bool, search_only: bool) -> None:
    await database.open()
    model = _model()
    toolbox = Toolbox(user, database, Embedder(model))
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
    commands.add_parser("token").add_argument("person", metavar="user_id", choices=sorted(PEOPLE))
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
    elif given.command == "token":
        print(issue(given.person))
    else:
        asyncio.run(ask(PEOPLE[given.person], given.question, given.plain, given.command == "search"))


if __name__ == "__main__":
    main()
