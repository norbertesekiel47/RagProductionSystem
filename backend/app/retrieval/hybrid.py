from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime

from app.db import async_session
from app.ingestion.embed import embed_texts
from app.models.chunk import Chunk
from app.models.document import Document
from app.retrieval.bm25_search import bm25_search
from app.retrieval.question_match import question_match
from app.retrieval.reranker import rerank as rerank_chunks
from app.retrieval.rrf import reciprocal_rank_fusion
from app.retrieval.vector_search import vector_search


async def hybrid_retrieve(
    query: str,
    top_k: int = 10,
    *,
    filters: dict[str, object] | None = None,
    rerank: bool = True,
    usage_sink: dict[str, object] | None = None,
) -> dict[str, object]:
    """Hybrid retrieval entrypoint.

    Returns a dict with:
        results: list of result dicts
        took_ms: int
    """
    start = time.time()
    filters = filters or {}

    raw_access_levels = filters.get("access_levels")
    access_levels: list[str] | None = None
    if isinstance(raw_access_levels, list) and len(raw_access_levels) > 0:
        access_levels = [str(x) for x in raw_access_levels]
    raw_departments = filters.get("departments")
    departments: list[str] | None = None
    if isinstance(raw_departments, list) and len(raw_departments) > 0:
        departments = [str(x) for x in raw_departments]
    raw_updated_after = filters.get("updated_after")
    updated_after: datetime | None = None
    if isinstance(raw_updated_after, datetime):
        updated_after = raw_updated_after
    include_superseded = bool(filters.get("include_superseded", False))

    # Embed query once
    query_embeddings = await embed_texts([query], usage_sink=usage_sink)
    query_embedding = query_embeddings[0]

    # Run searches in parallel
    vector_results, bm25_results, question_results = await asyncio.gather(
        vector_search(
            query_embedding,
            top_k * 3,
            access_levels=access_levels,
            departments=departments,
            updated_after=updated_after,
            include_superseded=include_superseded,
        ),
        bm25_search(
            query,
            top_k * 3,
            access_levels=access_levels,
            departments=departments,
            updated_after=updated_after,
            include_superseded=include_superseded,
        ),
        question_match(
            query_embedding,
            top_k * 3,
            access_levels=access_levels,
            departments=departments,
            updated_after=updated_after,
            include_superseded=include_superseded,
        ),
    )

    # RRF fusion
    fused = reciprocal_rank_fusion(vector_results, bm25_results, question_results)

    # Limit to top candidates for reranking / return
    candidate_limit = top_k * 2 if rerank else top_k
    fused = fused[:candidate_limit]

    # Fetch chunk + document details for candidates
    chunk_ids = [cid for cid, _score in fused]
    chunk_map: dict[uuid.UUID, Chunk] = {}
    doc_map: dict[uuid.UUID, Document] = {}

    if chunk_ids:
        async with async_session() as session:
            from sqlalchemy import select

            stmt = select(Chunk).where(Chunk.id.in_(chunk_ids))
            result = await session.execute(stmt)
            for chunk in result.scalars().all():
                chunk_map[chunk.id] = chunk

            doc_ids = list({c.document_id for c in chunk_map.values()})
            if doc_ids:
                stmt_doc = select(Document).where(Document.id.in_(doc_ids))
                doc_result = await session.execute(stmt_doc)
                for doc in doc_result.scalars().all():
                    doc_map[doc.id] = doc

    # Build candidate tuples for reranker: (chunk_id, text, rrf_score)
    candidates: list[tuple[uuid.UUID, str, float]] = []
    for cid, rrf_score in fused:
        c = chunk_map.get(cid)
        if c is None:
            continue
        # Give table chunks richer context for the cross-encoder
        rerank_text = c.text
        if c.chunk_type == "table" and c.section_heading:
            rerank_text = f"{c.section_heading}: {c.text}"
        candidates.append((cid, rerank_text, rrf_score))

    # Rerank if enabled
    if rerank and candidates:
        reranked = await rerank_chunks(query, candidates, top_k)
    else:
        reranked = [(cid, score) for cid, _text, score in candidates[:top_k]]

    # Build match_sources map
    vector_ids = {cid for cid, _ in vector_results}
    bm25_ids = {cid for cid, _ in bm25_results}
    question_ids = {cid for cid, _ in question_results}

    results: list[dict[str, object]] = []
    for cid, score in reranked:
        c = chunk_map.get(cid)
        if c is None:
            continue
        d = doc_map.get(c.document_id)
        if d is None:
            continue

        sources: list[str] = []
        if cid in vector_ids:
            sources.append("vector")
        if cid in bm25_ids:
            sources.append("bm25")
        if cid in question_ids:
            sources.append("question")
        if not sources:
            sources.append("hybrid")

        results.append({
            "chunk_id": str(cid),
            "document_id": str(c.document_id),
            "document_filename": d.filename,
            "section_heading": c.section_heading or "",
            "page_number": c.page_number,
            "version": c.version,
            "text": c.text,
            "score": round(score, 6),
            "match_sources": sources,
            "access_level": c.access_level,
            "superseded_by": str(d.superseded_by) if d.superseded_by else None,
        })

    took_ms = int((time.time() - start) * 1000)
    return {
        "results": results,
        "took_ms": took_ms,
    }
