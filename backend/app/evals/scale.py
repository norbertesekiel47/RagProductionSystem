"""How search behaves with twenty times the pages, still under the access rules.

At its real size Postgres reads every passage, because that is cheaper than using the vector index. So this
fills a database of its own with copies of every page. Each copy keeps its access groups, and its vectors are
moved a little, so that the index has different points to tell apart.

    OWNER_DATABASE_URL=.../handbook_scale python -m app.cli setup
    OWNER_DATABASE_URL=.../handbook_scale python -m app.evals scale
"""

from __future__ import annotations

import time
from datetime import date
from statistics import mean
from typing import Any

import psycopg

from app.core.db import Connection, Database, rows
from app.core.settings import settings
from app.core.users import User
from app.evals.dataset import load_questions
from app.evals.metrics import percentile
from app.evals.run import PEOPLE
from app.llm.vectors import Embedder, Vector, literal
from app.retrieval.search import PREPARE_INDEX, VECTOR_QUERY, search

COPIES = 19
NOISE = 0.06  # per dimension of a unit vector. A copy ends up about 0.8 similar to its original
WANTED, TOP = 40, 10

_COPY = """
SET LOCAL session_replication_role = replica;  -- groups and dates are copied here, so the triggers can rest
SET LOCAL maintenance_work_mem = '1GB';
SET LOCAL max_parallel_maintenance_workers = 0;  -- parallel ones need more shared memory than Docker gives
DROP INDEX chunks_embedding;
INSERT INTO documents (id, source, title, url, groups, effective_from, effective_to, sha256, body)
     SELECT id || '~' || n, source || '~' || n, title, url, groups, effective_from, effective_to, sha256, body
       FROM documents, generate_series(1, {copies}) AS n;
INSERT INTO chunks (id, document_id, ordinal, kind, heading, body, start_char, end_char, n_terms, embedding,
                    groups, effective_from, effective_to)
     SELECT c.id || '~' || n, document_id || '~' || n, ordinal, kind, heading, body, start_char, end_char, n_terms,
            (SELECT array_agg(v + {noise} * (random() - 0.5) * 2 + 0 * n)::real[]::halfvec(512)
               FROM unnest(c.embedding::vector::real[]) AS v),
            groups, effective_from, effective_to
       FROM chunks c, generate_series(1, {copies}) AS n;
INSERT INTO chunk_terms (lexeme, chunk_id, tf, groups)
     SELECT lexeme, chunk_id || '~' || n, tf, groups FROM chunk_terms, generate_series(1, {copies}) AS n;
CREATE INDEX chunks_embedding ON chunks USING hnsw (embedding halfvec_cosine_ops);
"""


def fill() -> None:
    if not settings.owner_database_url.endswith("_scale"):
        raise SystemExit("This multiplies the pages, so it only runs on a database whose name ends in _scale.")
    with psycopg.connect(settings.owner_database_url) as connection:
        copied = connection.execute("SELECT EXISTS (SELECT 1 FROM documents WHERE id LIKE '%~%')").fetchone()
        if copied is None or not copied[0]:
            connection.execute("SELECT setseed(0.5)")
            connection.execute(_COPY.format(copies=COPIES, noise=NOISE).encode())
    with psycopg.connect(settings.owner_database_url, autocommit=True) as connection:
        connection.execute("VACUUM ANALYZE")


async def measure(database: Database, embedder: Embedder) -> dict[str, Any]:
    questions = [question.question for question in load_questions() if embedder.cached(question.question)]
    vectors = dict(zip(questions, await embedder.embed(questions), strict=True))
    people = [await _as_person(database, PEOPLE[name], vectors) for name in ("new_hire", "admin")]
    async with database.reading_as(PEOPLE["admin"]) as connection:
        size = await rows(connection, "SELECT count(*) AS n FROM chunks")
    return {"passages": size[0]["n"], "queries": len(questions), "people": people}


async def _as_person(database: Database, person: User, vectors: dict[str, Vector]) -> dict[str, Any]:
    index_ms, exact_ms, whole_ms, kept, kept_top, used_index = [], [], [], [], [], True
    async with database.reading_as(person) as connection:
        visible = await rows(connection, "SELECT count(*) AS n FROM chunks")
        await connection.execute(PREPARE_INDEX)
        for question, vector in vectors.items():
            used_index = used_index and "chunks_embedding" in await _plan(connection, vector)
            fast, took = await _nearest(connection, vector)
            index_ms.append(took)
            await connection.execute("SET LOCAL enable_indexscan = off")
            true, took = await _nearest(connection, vector)
            exact_ms.append(took)
            await connection.execute("SET LOCAL enable_indexscan = on")
            kept.append(len(set(fast) & set(true)) / len(true))
            kept_top.append(len(set(fast[:TOP]) & set(true[:TOP])) / TOP)
            started = time.perf_counter()
            await search(connection, question, vector)
            whole_ms.append((time.perf_counter() - started) * 1000)
    return {
        "person": person.id,
        "can_open": visible[0]["n"],
        "used_index": used_index,
        "same_as_exact": {str(WANTED): round(mean(kept), 4), str(TOP): round(mean(kept_top), 4)},
        "index_ms": _spread(index_ms),
        "exact_ms": _spread(exact_ms),
        "whole_search_ms": _spread(whole_ms),
    }


def _spread(times: list[float]) -> dict[str, float]:
    return {"p50": round(percentile(times, 0.5), 1), "p95": round(percentile(times, 0.95), 1)}


def _params(vector: Vector) -> dict[str, Any]:
    return {"vector": literal(vector), "as_of": date.today(), "document": None, "limit": WANTED}


async def _plan(connection: Connection, vector: Vector) -> str:
    return str(await rows(connection, "EXPLAIN " + VECTOR_QUERY, _params(vector)))


async def _nearest(connection: Connection, vector: Vector) -> tuple[list[str], float]:
    started = time.perf_counter()
    found = await rows(connection, VECTOR_QUERY, _params(vector))
    return [row["id"] for row in found], (time.perf_counter() - started) * 1000
