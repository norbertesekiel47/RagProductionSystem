"""The check that stops a change from making search worse. It needs no API key and costs nothing.

It searches with the vectors that ship in the repo, scores the result, and compares it with the stored
floor in evals/results/gate.json. Continuous integration fails when a score drops below its floor.
It uses the development questions only. A change to search is adjusted until this passes, and the held-out
questions must have no say in that.
"""

from __future__ import annotations

import json
from statistics import mean

from app.agent.tools import PASSAGES_PER_SEARCH
from app.core.db import Database
from app.evals.dataset import RESULTS, load_questions
from app.evals.metrics import met_at, reciprocal_rank
from app.evals.metrics import recall as recall_of
from app.evals.probes import about_today, in_a_sentence, rare_terms
from app.evals.run import PEOPLE
from app.llm.vectors import Embedder
from app.retrieval.search import search

PATH = RESULTS / "gate.json"
SLACK = 0.01  # Rounding, not room for a worse search. One lost question moves recall by 0.025.


async def measure(database: Database, embedder: Embedder) -> dict[str, float]:
    questions = about_today(load_questions("dev"))
    vectors = await embedder.embed([question.question for question in questions])
    ranks = []
    for question, vector in zip(questions, vectors, strict=True):
        async with database.reading_as(PEOPLE[question.persona]) as connection:
            hits = await search(connection, question.question, vector, limit=PASSAGES_PER_SEARCH)
        ranks.append(met_at(question.needs, [(hit.document_id, hit.body) for hit in hits]))
    names, names_in_questions = [], []
    terms = await rare_terms(database)
    vectors = await embedder.embed([in_a_sentence(term) for term in terms])
    for term, vector in zip(terms, vectors, strict=True):
        async with database.reading_as(PEOPLE["admin"]) as connection:
            alone = await search(connection, term.text, None, limit=PASSAGES_PER_SEARCH)
            inside = await search(connection, in_a_sentence(term), vector, limit=PASSAGES_PER_SEARCH)
        names.append(any(hit.chunk_id in term.chunk_ids for hit in alone))
        names_in_questions.append(any(hit.chunk_id in term.chunk_ids for hit in inside))
    return {
        "recall": round(mean(recall_of(row, 100) for row in ranks), 4),
        "mrr": round(mean(reciprocal_rank(row) for row in ranks), 4),
        "name_recall_keywords_only": round(mean(names), 4),
        "name_in_question_recall": round(mean(names_in_questions), 4),
    }


def compare(now: dict[str, float], floor: dict[str, float]) -> list[str]:
    """What got worse. A score with no measurement counts as worse, never as fine."""
    return [
        f"{name}: {now.get(name, 'missing')} is below {value}"
        for name, value in floor.items()
        if not now.get(name, -1.0) >= value - SLACK
    ]


async def gate(database: Database, embedder: Embedder, *, update: bool) -> bool:
    now = await measure(database, embedder)
    if update:
        PATH.write_text(json.dumps(now, indent=1) + "\n")
    worse = compare(now, json.loads(PATH.read_text()))
    for name, value in now.items():
        print(f"{name:32} {value}")
    print("\n".join(["Search got worse:", *worse]) if worse else "Search is as good as before.")
    return not worse
