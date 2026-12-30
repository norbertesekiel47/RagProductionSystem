"""What search is tested with, besides the questions: names and codes picked from the pages by a rule."""

from __future__ import annotations

import random
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.core.db import Database, rows
from app.evals.dataset import Question, is_current
from app.evals.run import PEOPLE


@dataclass(frozen=True)
class Term:
    """An exact-term query and the passages that contain it."""

    text: str
    chunk_ids: frozenset[str]


def about_today(questions: Sequence[Question]) -> list[Question]:
    return [
        question
        for question in questions
        if question.answerable
        and all(any(is_current(source.document_id) for source in need.any_of) for need in question.needs)
    ]


async def rare_terms(database: Database) -> list[Term]:
    async with database.reading_as(PEOPLE["admin"]) as connection:
        chunks = await rows(connection, "SELECT id, heading, body FROM chunks WHERE effective_to IS NULL")
    return pick_rare_terms(chunks)


def pick_rare_terms(chunks: Sequence[Mapping[str, str]], count: int = 60) -> list[Term]:
    """Names and codes, such as "PTIN" or "Teleport", that few passages contain. Chosen by rule and seed."""
    where: dict[str, set[str]] = defaultdict(set)
    for chunk in chunks:
        # Inside a sentence, a capital letter or a digit marks a name or a code.
        for word in set(re.findall(r"(?<=[a-z,] )(?:[A-Z][A-Za-z0-9]{3,}|[A-Z]{2,}[0-9]*)\b", chunk["body"])):
            where[word].add(chunk["id"])
    everywhere = " ".join(f"{chunk['heading']} {chunk['body']}".lower() for chunk in chunks)
    rare = [
        Term(word, frozenset(ids))
        for word, ids in sorted(where.items())
        if len(ids) <= 3 and len(re.findall(rf"\b{re.escape(word.lower())}\b", everywhere)) <= 4
    ]
    return random.Random(7).sample(rare, min(count, len(rare)))


def in_a_sentence(term: Term) -> str:
    return f"what is our rule about {term.text} and who do I ask"
