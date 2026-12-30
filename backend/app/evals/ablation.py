"""What each part of retrieval adds, measured without a language model writing answers.

Two sets of queries:
- the questions, which were written in different words from the pages on purpose;
- exact terms, picked by rule: a rare name or code that appears in one to three passages. People do type
  these, and the question set says nothing about them.

Only questions about today's rules are used. A question about an old version needs the agent to ask for
that version, which plain retrieval cannot do.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np
from openai import AsyncOpenAI

from app.agent.tools import PASSAGES_PER_SEARCH
from app.core.db import Database, rows
from app.core.settings import ROOT, settings
from app.core.users import User
from app.evals.dataset import Question, load_questions
from app.evals.metrics import interval, met_at, ndcg, percentile, recall, reciprocal_rank
from app.evals.probes import Term, about_today, in_a_sentence, rare_terms
from app.evals.rerank import CrossEncoder
from app.evals.run import PEOPLE
from app.llm.vectors import Embedder, Vector
from app.retrieval.search import Hit, Weights, fuse, load, search

CACHE = ROOT / ".cache" / "ablation"
DEPTH = 10
POOL = 30
Rank = Callable[[User, str, int], Awaitable[list[Hit]]]  # person, query, how many

_TS_RANK = """
WITH words AS (SELECT string_agg(quote_literal(w), ' | ')::tsquery AS q
                 FROM unnest(tsvector_to_array(to_tsvector('english', %(query)s))) w)
SELECT c.id FROM chunks c, words, to_tsvector('english', c.heading || ' ' || c.body) AS ts
 WHERE ts @@ words.q AND c.effective_to IS NULL ORDER BY ts_rank_cd(ts, words.q, 1) DESC, c.id LIMIT %(limit)s"""


class Ablation:
    def __init__(self, database: Database, embedder: Embedder) -> None:
        self._database = database
        self._embedder = embedder
        self._stored: dict[Path, dict[str, list[float]]] = {}
        self._client = AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value() or "none")

    def with_weights(self, weights: Weights) -> Rank:
        async def rank(user: User, query: str, limit: int) -> list[Hit]:
            vector = (await self._embedder.embed([query], remember=True))[0]
            async with self._database.reading_as(user) as connection:
                return await search(connection, query, vector, limit=limit, weights=weights)

        return rank

    def ts_rank(self) -> Rank:
        async def rank(user: User, query: str, limit: int) -> list[Hit]:
            async with self._database.reading_as(user) as connection:
                ids = [row["id"] for row in await rows(connection, _TS_RANK, {"query": query, "limit": limit})]
                found = await load(connection, ids)
            return [found[item] for item in ids]

        return rank

    def reranked(self, name: str, weights: Weights) -> Rank:
        first, encoder = self.with_weights(weights), CrossEncoder(name)
        done: dict[tuple[str, str], list[Hit]] = {}

        async def rank(user: User, query: str, limit: int) -> list[Hit]:
            if (user.id, query) not in done:
                hits = await first(user, query, POOL)
                scores = await encoder.score(query, [f"{hit.heading}\n{hit.body}" for hit in hits])
                done[user.id, query] = [hits[n] for n in sorted(range(len(hits)), key=lambda n: -scores[n])]
            return done[user.id, query][:limit]

        return rank

    async def in_memory(self, model: str, dimensions: int, *, questions: bool) -> Rank:
        """Rank by a different embedding, or by questions a model wrote for each passage."""
        async with self._database.reading_as(PEOPLE["admin"]) as connection:
            chunks = await rows(
                connection, "SELECT id, heading, body, groups FROM chunks WHERE effective_to IS NULL ORDER BY id"
            )
        texts = [f"{chunk['heading']}\n{chunk['body']}" for chunk in chunks]
        owner = list(range(len(chunks)))
        if questions:
            written = await self._questions([chunk["id"] for chunk in chunks], texts)
            pairs = [(n, text) for n, chunk in enumerate(chunks) for text in written[chunk["id"]]]
            owner, texts = [n for n, _ in pairs], [text for _, text in pairs]
        matrix = await self._vectors(model, dimensions, texts)
        base = self.with_weights(Weights(keyword=0, names=0))

        async def rank(user: User, query: str, limit: int) -> list[Hit]:
            query_vector = (await self._vectors(model, dimensions, [query]))[0]
            best = np.full(len(chunks), -9.0)
            np.maximum.at(best, owner, matrix @ query_vector)
            allowed = [bool(set(chunk["groups"]) & set(user.groups)) for chunk in chunks]
            best[~np.array(allowed)] = -9
            ids = [chunks[n]["id"] for n in np.argsort(-best)[:POOL]]
            if questions:
                ids = [
                    item
                    for item, _ in fuse([(ids, 1.0), ([hit.chunk_id for hit in await base(user, query, POOL)], 1.0)])
                ]
            async with self._database.reading_as(user) as connection:
                found = await load(connection, ids[:limit])
            return [found[item] for item in ids[:limit]]

        return rank

    async def _vectors(self, model: str, dimensions: int, texts: list[str]) -> Any:
        """Embeddings for a comparison, cached on disk so a rerun costs nothing."""
        path = CACHE / f"{model}-{dimensions}.json"
        if path not in self._stored:
            self._stored[path] = json.loads(path.read_text()) if path.exists() else {}
        stored = self._stored[path]
        missing = [text for text in dict.fromkeys(texts) if text not in stored]
        for start in range(0, len(missing), 200):
            batch = missing[start : start + 200]
            reply = await self._client.embeddings.create(model=model, input=batch, dimensions=dimensions)
            stored |= {text: item.embedding for text, item in zip(batch, reply.data, strict=True)}
        if missing:
            CACHE.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(stored))
        vectors: Vector = np.array([stored[text] for text in texts], dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    async def _questions(self, ids: list[str], texts: list[str]) -> dict[str, list[str]]:
        """Three questions per passage, written once by a small model. See `write_questions.py`."""
        path = CACHE / "generated_questions.json"
        if not path.exists():
            raise SystemExit(f"{path} is missing: run `python -m app.evals.write_questions` first (about $0.09)")
        stored: dict[str, list[str]] = json.loads(path.read_text())
        return {item: stored.get(item, []) for item in ids}


async def _finds(rank: Rank, term: Term, query: str) -> float:
    hits = await rank(PEOPLE["admin"], query, PASSAGES_PER_SEARCH)
    return float(any(hit.chunk_id in term.chunk_ids for hit in hits))


async def score(rank: Rank, questions: Sequence[Question], terms: Sequence[Term]) -> dict[str, Any]:
    one_search, deep = [], list[list[int | None]]()
    for question in questions:
        person = PEOPLE[question.persona]
        hits = await rank(person, question.question, PASSAGES_PER_SEARCH)
        met = met_at(question.needs, [(hit.document_id, hit.body) for hit in hits])
        one_search.append(recall(met, len(hits)))
        hits = await rank(person, question.question, DEPTH)
        deep.append(met_at(question.needs, [(hit.document_id, hit.body) for hit in hits]))
    alone = [await _finds(rank, term, term.text) for term in terms]
    inside = [await _finds(rank, term, in_a_sentence(term)) for term in terms]
    low, high = interval(one_search)
    return {
        "questions": len(questions),
        # Everything one search hands to the agent: six passages, plus up to two for a rare name.
        "recall": round(mean(one_search), 3),
        "recall_low": round(low, 3),
        "recall_high": round(high, 3),
        "recall_at_10": round(mean(recall(row, DEPTH) for row in deep), 3),
        "mrr": round(mean(reciprocal_rank(row) for row in deep), 3),
        "ndcg_at_10": round(mean(ndcg(row, DEPTH) for row in deep), 3),
        "names": len(terms),
        "name_recall": round(mean(alone), 3),
        "name_in_sentence_recall": round(mean(inside), 3),
    }


async def times(ranks: dict[str, Rank], questions: Sequence[Question]) -> dict[str, dict[str, float]]:
    """How long one search takes. Every kind of search answers a question before the next question starts, so when
    something else keeps the computer busy, it slows all of them and not one."""
    seconds: dict[str, list[float]] = {name: [] for name in ranks}
    for rank in ranks.values():
        await rank(PEOPLE["admin"], "a first search, to warm up", PASSAGES_PER_SEARCH)
    for question in questions:
        for name, rank in ranks.items():
            started = time.perf_counter()
            await rank(PEOPLE[question.persona], question.question, PASSAGES_PER_SEARCH)
            seconds[name].append(time.perf_counter() - started)
    return {
        name: {"ms_p50": round(1000 * percentile(took, 0.5), 1), "ms_p95": round(1000 * percentile(took, 0.95), 1)}
        for name, took in seconds.items()
    }


async def run(database: Database, embedder: Embedder, split: str) -> list[dict[str, Any]]:
    bench, chosen = Ablation(database, embedder), Weights()
    old_model = await bench.in_memory("text-embedding-3-small", 512, questions=False)
    generated = await bench.in_memory(settings.embedding_model, settings.embedding_dimensions, questions=True)
    plan: list[tuple[str, str, Rank]] = [
        ("vector, small model", "text-embedding-3-small, 512 dimensions", old_model),
        ("vector", "text-embedding-3-large, 512 dimensions", bench.with_weights(Weights(keyword=0, names=0))),
        ("Postgres ts_rank", "built-in full-text ranking", bench.ts_rank()),
        ("BM25", "our SQL, on an index", bench.with_weights(Weights(vector=0, keyword=1, names=0))),
        ("vector + BM25, equal", "rank fusion, weights 1 and 1", bench.with_weights(Weights(keyword=1, names=0))),
        ("vector + BM25, light", f"weights 1 and {chosen.keyword}", bench.with_weights(replace(chosen, names=0))),
        ("vector + BM25, light + rare names", "this is what ships", bench.with_weights(chosen)),
        ("shipped + MiniLM re-ranker", "top 30 reordered", bench.reranked("Xenova/ms-marco-MiniLM-L-6-v2", chosen)),
        ("shipped + Jina re-ranker", "top 30 reordered", bench.reranked("jinaai/jina-reranker-v1-turbo-en", chosen)),
        ("vector + generated questions", "three questions written per passage", generated),
    ]
    questions, terms = about_today(load_questions(split)), await rare_terms(database)
    # Embed every query first, so the timings are of the search and not of the embedding call.
    await embedder.embed(
        [q.question for q in questions] + [t.text for t in terms] + [in_a_sentence(t) for t in terms], remember=True
    )
    # Timed before they are scored, because a re-ranker remembers its results. The two that rank in Python's memory
    # are not timed: the others use an index in Postgres, so the numbers would not compare.
    in_memory = (old_model, generated)
    took = await times({name: rank for name, _, rank in plan if rank not in in_memory}, questions)
    out = []
    for name, detail, rank in plan:
        speed = took.get(name, {"ms_p50": None, "ms_p95": None})
        out.append({"name": name, "detail": detail, **await score(rank, questions, terms), **speed})
        print({key: value for key, value in out[-1].items() if key not in ("detail", "questions", "names")})
    return out
