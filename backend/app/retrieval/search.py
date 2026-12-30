"""Search. Every query here runs on a connection from `Database.reading_as`, so row-level security has
already removed what the person may not see before anything is ranked or counted."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from app.core.db import Connection, rows
from app.llm.vectors import Vector, literal


@dataclass(frozen=True)
class Weights:
    """How much each ranking counts when they are fused. Chosen on the dev questions: see the ablation
    table in the README. A re-ranking model and generated questions were tried too, and did not pay.

    `names` is how many places are added for passages that hold a rare word from the query, such as "PTIN".
    Embeddings blur names and codes, and ordinary words drown them in the keyword ranking. They come on top
    of the usual results, because giving them a vote instead pushed better passages out.
    """

    vector: float = 1.0
    keyword: float = 0.1
    names: int = 2
    candidates: int = 40


def in_force(starts: date, ends: date | None) -> bool:
    """A page can be added before it starts, so having no end date is not enough."""
    return starts <= date.today() and (ends is None or ends > date.today())


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    document_id: str
    source: str
    title: str
    heading: str
    body: str
    kind: str
    ordinal: int
    effective_from: date
    effective_to: date | None
    score: float = 0.0
    ranks: dict[str, int] = field(default_factory=dict)

    @property
    def current(self) -> bool:
        return in_force(self.effective_from, self.effective_to)


# Which version of a page counts: today's, or the one in force on a given day.
# A search inside one document ignores dates, because the document is already one version.
_IN_FORCE = """(c.document_id = %(document)s::text OR (%(document)s::text IS NULL
                AND c.effective_from <= %(as_of)s::date
                AND (c.effective_to IS NULL OR c.effective_to > %(as_of)s::date)))"""

VECTOR_QUERY = f"""SELECT c.id FROM chunks c WHERE {_IN_FORCE}
              ORDER BY c.embedding <=> %(vector)s::halfvec LIMIT %(limit)s"""

# Keep walking the index until enough visible rows are found, however many the policy hides.
PREPARE_INDEX = "SET LOCAL hnsw.iterative_scan = strict_order; SET LOCAL hnsw.ef_search = 400"

# BM25 with k1 = 1.2 and b = 0.75. Document counts cover only rows this person can see, so scores say
# nothing about documents they cannot.
_BM25 = f"""
WITH words AS (SELECT unnest(tsvector_to_array(to_tsvector('english', %(query)s))) AS lexeme),
     totals AS MATERIALIZED (SELECT count(*)::float AS n, greatest(avg(c.n_terms), 1)::float AS mean
                  FROM chunks c WHERE {_IN_FORCE}),
     found AS (SELECT t.chunk_id, t.tf, c.n_terms, count(*) OVER (PARTITION BY t.lexeme) AS df
                 FROM words JOIN chunk_terms t USING (lexeme) JOIN chunks c ON c.id = t.chunk_id
                WHERE {_IN_FORCE})
SELECT chunk_id AS id,
       sum(ln(1 + (n - df + 0.5) / (df + 0.5)) * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * n_terms / mean))) AS score,
       min(df) <= least(3, max(n) / 100) AS has_name
  FROM found, totals GROUP BY chunk_id ORDER BY score DESC, chunk_id LIMIT %(limit)s"""

_LOAD = """SELECT c.id, c.document_id, d.source, d.title, c.heading, c.body, c.kind, c.ordinal,
                  c.effective_from, c.effective_to
             FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.id = ANY(%s)"""


def fuse(rankings: Sequence[tuple[Sequence[str], float]], k: int = 60) -> list[tuple[str, float]]:
    """Weighted reciprocal rank fusion: a passage scores weight / (k + rank) in each list that has it."""
    scores: dict[str, float] = {}
    for ranking, weight in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + weight / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


async def search(
    connection: Connection,
    query: str,
    vector: Vector | None,
    *,
    limit: int = 6,
    as_of: date | None = None,
    document_id: str | None = None,
    weights: Weights | None = None,
) -> list[Hit]:
    """The best `limit` passages for a query, then up to `weights.names` more that hold a rare name from it.
    With no date it searches what is in force today. With no vector (no API key) it ranks by keywords alone."""
    weights = weights or Weights()
    day = as_of or date.today()
    params: dict[str, Any] = {"query": query, "as_of": day, "document": document_id, "limit": weights.candidates}
    rankings: dict[str, tuple[list[str], float]] = {}
    named: list[str] = []
    if vector is not None and weights.vector:
        params["vector"] = literal(vector)
        await connection.execute(PREPARE_INDEX)
        rankings["vector"] = [row["id"] for row in await rows(connection, VECTOR_QUERY, params)], weights.vector
    if weights.keyword or vector is None:
        found = await rows(connection, _BM25, params)
        rankings["keyword"] = [row["id"] for row in found], weights.keyword or 1.0
        if document_id is None:
            named = [row["id"] for row in found if row["has_name"]]

    best = fuse(list(rankings.values()))[:limit]
    top = {item for item, _ in best}
    best += [(item, 0.0) for item in named if item not in top][: weights.names]
    hits = await load(connection, [item for item, _ in best])
    places = {name: {item: rank for rank, item in enumerate(ids, 1)} for name, (ids, _) in rankings.items()}
    return [
        replace(
            hits[item],
            score=score,
            ranks={name: place[item] for name, place in places.items() if item in place},
        )
        for item, score in best
        if item in hits
    ]


async def around(connection: Connection, hit: Hit, reach: int = 2) -> list[Hit]:
    """The passages just before and after one passage, in page order, with the passage itself."""
    found = await rows(
        connection,
        "SELECT id FROM chunks WHERE document_id = %s AND ordinal BETWEEN %s AND %s",
        (hit.document_id, hit.ordinal - reach, hit.ordinal + reach),
    )
    loaded = await load(connection, [row["id"] for row in found])
    return sorted(loaded.values(), key=lambda item: item.ordinal)


async def versions(connection: Connection, source: str) -> list[dict[str, Any]]:
    found = await rows(
        connection,
        "SELECT id, title, effective_from, effective_to FROM documents WHERE source = %s ORDER BY effective_from",
        (source,),
    )
    return [{**row, "current": in_force(row["effective_from"], row["effective_to"])} for row in found]


async def load(connection: Connection, chunk_ids: Sequence[str]) -> dict[str, Hit]:
    """Read passages by id. An id this person may not see is simply absent."""
    found = await rows(connection, _LOAD, (list(chunk_ids),))
    return {row["id"]: Hit(chunk_id=row.pop("id"), **row) for row in found}
