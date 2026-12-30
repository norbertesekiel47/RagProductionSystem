"""Search. Every query here runs on a connection from `Database.reading_as`, so row-level security has
already removed what the person may not see before anything is ranked or counted."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Literal

from app.core.db import Connection, rows
from app.llm.vectors import Vector, literal
from app.retrieval.rerank import Reranker

Keyword = Literal["bm25", "ts_rank", "off"]


@dataclass(frozen=True)
class Stages:
    """Which parts of retrieval run. The ablation table in the README turns these on one at a time."""

    vector: bool = True
    keyword: Keyword = "bm25"
    questions: bool = False
    rerank: bool = True
    candidates: int = 40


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


# Which version of a page counts: today's, or the one in force on a given day.
# A search inside one document ignores dates, because the document is already one version.
_IN_FORCE = """(c.document_id = %(document)s::text OR (%(document)s::text IS NULL
                AND c.effective_from <= coalesce(%(as_of)s::date, 'infinity')
                AND (c.effective_to IS NULL OR c.effective_to > %(as_of)s::date)))"""

_VECTOR = f"""SELECT c.id FROM chunks c WHERE {_IN_FORCE}
              ORDER BY c.embedding <=> %(vector)s::halfvec LIMIT %(limit)s"""

_QUESTIONS = f"""SELECT c.id, min(q.distance) AS distance
                   FROM (SELECT chunk_id, embedding <=> %(vector)s::halfvec AS distance FROM chunk_questions
                          ORDER BY embedding <=> %(vector)s::halfvec LIMIT %(limit)s * 3) q
                   JOIN chunks c ON c.id = q.chunk_id WHERE {_IN_FORCE}
                  GROUP BY c.id ORDER BY distance LIMIT %(limit)s"""

# BM25 with k1 = 1.2 and b = 0.75. Document counts cover only rows this person can see, so scores say
# nothing about documents they cannot.
_BM25 = f"""
WITH words AS (SELECT unnest(tsvector_to_array(to_tsvector('english', %(query)s))) AS lexeme),
     totals AS (SELECT count(*)::float AS n, greatest(avg(c.n_terms), 1)::float AS mean
                  FROM chunks c WHERE {_IN_FORCE}),
     found AS (SELECT t.chunk_id, t.tf, c.n_terms, count(*) OVER (PARTITION BY t.lexeme) AS df
                 FROM words JOIN chunk_terms t USING (lexeme) JOIN chunks c ON c.id = t.chunk_id
                WHERE {_IN_FORCE})
SELECT chunk_id AS id,
       sum(ln(1 + (n - df + 0.5) / (df + 0.5)) * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * n_terms / mean))) AS score
  FROM found, totals GROUP BY chunk_id ORDER BY score DESC, chunk_id LIMIT %(limit)s"""

_TS_RANK = f"""
WITH words AS (SELECT string_agg(quote_literal(w), ' | ')::tsquery AS q
                 FROM unnest(tsvector_to_array(to_tsvector('english', %(query)s))) w)
SELECT c.id FROM chunks c, words WHERE c.ts @@ words.q AND {_IN_FORCE}
 ORDER BY ts_rank_cd(c.ts, words.q, 1) DESC, c.id LIMIT %(limit)s"""

_LOAD = """SELECT c.id, c.document_id, d.source, d.title, c.heading, c.body, c.kind, c.ordinal,
                  c.effective_from, c.effective_to
             FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.id = ANY(%s)"""


def fuse(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: a passage scores 1 / (k + rank) in each list that has it."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


async def search(
    connection: Connection,
    query: str,
    vector: Vector | None,
    *,
    limit: int = 6,
    as_of: date | None = None,
    document_id: str | None = None,
    stages: Stages | None = None,
    reranker: Reranker | None = None,
) -> list[Hit]:
    stages = stages or Stages()
    params: dict[str, Any] = {
        "query": query,
        "as_of": as_of,
        "document": document_id,
        "limit": stages.candidates,
    }
    rankings: dict[str, list[str]] = {}
    if vector is not None and (stages.vector or stages.questions):
        params["vector"] = literal(vector)
        # Keep walking the index until enough visible rows are found, however many the policy hides.
        await connection.execute("SET LOCAL hnsw.iterative_scan = strict_order; SET LOCAL hnsw.ef_search = 100")
    if vector is not None and stages.vector:
        rankings["vector"] = [row["id"] for row in await rows(connection, _VECTOR, params)]
    if vector is not None and stages.questions:
        rankings["questions"] = [row["id"] for row in await rows(connection, _QUESTIONS, params)]
    if stages.keyword == "bm25":
        rankings["keyword"] = [row["id"] for row in await rows(connection, _BM25, params)]
    elif stages.keyword == "ts_rank":
        rankings["keyword"] = [row["id"] for row in await rows(connection, _TS_RANK, params)]

    fused = fuse(list(rankings.values()))[: stages.candidates]
    hits = await load(connection, [item for item, _ in fused])
    places = {name: {item: rank for rank, item in enumerate(ids, 1)} for name, ids in rankings.items()}
    scored = [
        replace(
            hits[item],
            score=score,
            ranks={name: place[item] for name, place in places.items() if item in place},
        )
        for item, score in fused
        if item in hits
    ]
    if stages.rerank and reranker is not None and scored:
        scores = await reranker.score(query, [f"{hit.heading}\n{hit.body}" for hit in scored])
        scored = [replace(hit, score=score) for hit, score in zip(scored, scores, strict=True)]
        scored.sort(key=lambda hit: (-hit.score, hit.chunk_id))
    return scored[:limit]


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
    return await rows(
        connection,
        "SELECT id, title, effective_from, effective_to FROM documents WHERE source = %s ORDER BY effective_from",
        (source,),
    )


async def load(connection: Connection, chunk_ids: Sequence[str]) -> dict[str, Hit]:
    """Read passages by id. An id this person may not see is simply absent."""
    found = await rows(connection, _LOAD, (list(chunk_ids),))
    return {row["id"]: Hit(chunk_id=row.pop("id"), **row) for row in found}
