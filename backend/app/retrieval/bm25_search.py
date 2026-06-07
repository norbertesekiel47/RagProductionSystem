from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime

from rank_bm25 import BM25Okapi  # type: ignore[import-not-found,import-untyped]
from sqlalchemy import select

from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document

# Per-process corpus cache
_corpus_bm25: BM25Okapi | None = None
_corpus_chunk_ids: list[uuid.UUID] = []
_corpus_tokenized: list[list[str]] = []
_corpus_cache_key: str | None = None


def _tokenize(text: str) -> list[str]:
    """Simple tokenizer for BM25."""
    return text.lower().split()


def _make_cache_key(
    *,
    access_levels: list[str] | None = None,
    departments: list[str] | None = None,
    updated_after: datetime | None = None,
    include_superseded: bool = False,
) -> str:
    """Deterministic cache key for a set of filter parameters."""
    payload = {
        "access_levels": sorted(access_levels) if access_levels else None,
        "departments": sorted(departments) if departments else None,
        "updated_after": updated_after.isoformat() if updated_after else None,
        "include_superseded": include_superseded,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _build_corpus(
    *,
    access_levels: list[str] | None = None,
    departments: list[str] | None = None,
    updated_after: datetime | None = None,
    include_superseded: bool = False,
) -> None:
    """Build or refresh the BM25 corpus from the current database state."""
    global _corpus_bm25, _corpus_chunk_ids, _corpus_tokenized, _corpus_cache_key
    levels = access_levels if access_levels is not None else ["all_employees"]

    async with async_session() as session:
        stmt = (
            select(Chunk)
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.access_level.in_(levels))
            .where(Chunk.text.is_not(None))
        )

        if not include_superseded:
            stmt = stmt.where(Document.superseded_by.is_(None))

        if departments:
            stmt = stmt.where(Chunk.department.in_(departments))

        if updated_after:
            stmt = stmt.where(Chunk.updated_at > updated_after)

        result = await session.execute(stmt)
        chunks = result.scalars().all()

        _corpus_tokenized = [_tokenize(c.text) for c in chunks]
        _corpus_bm25 = BM25Okapi(_corpus_tokenized) if _corpus_tokenized else None
        _corpus_chunk_ids = [c.id for c in chunks]
        _corpus_cache_key = _make_cache_key(
            access_levels=access_levels,
            departments=departments,
            updated_after=updated_after,
            include_superseded=include_superseded,
        )


def invalidate_bm25_cache() -> None:
    """Invalidate the per-process BM25 corpus cache. Call after ingest."""
    global _corpus_bm25, _corpus_chunk_ids, _corpus_tokenized, _corpus_cache_key
    _corpus_bm25 = None
    _corpus_chunk_ids = []
    _corpus_tokenized = []
    _corpus_cache_key = None


async def bm25_search(
    query: str,
    top_k: int,
    *,
    access_levels: list[str] | None = None,
    departments: list[str] | None = None,
    updated_after: datetime | None = None,
    include_superseded: bool = False,
) -> list[tuple[uuid.UUID, float]]:
    """Return list of (chunk_id, bm25_score) ordered by score descending."""
    global _corpus_bm25, _corpus_chunk_ids, _corpus_tokenized, _corpus_cache_key

    requested_key = _make_cache_key(
        access_levels=access_levels,
        departments=departments,
        updated_after=updated_after,
        include_superseded=include_superseded,
    )

    # Build corpus if not cached or filter params changed
    if _corpus_bm25 is None or _corpus_cache_key != requested_key:
        await _build_corpus(
            access_levels=access_levels,
            departments=departments,
            updated_after=updated_after,
            include_superseded=include_superseded,
        )

    if _corpus_bm25 is None or not _corpus_chunk_ids:
        return []

    query_tokens = _tokenize(query)
    scores = _corpus_bm25.get_scores(query_tokens)

    scored = [
        (_corpus_chunk_ids[i], float(scores[i]))
        for i in range(len(_corpus_chunk_ids))
        if scores[i] > 0
    ]
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]
