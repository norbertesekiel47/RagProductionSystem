from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.schemas import RetrieveRequest, RetrieveResponse, RetrieveResultItem
from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document

router = APIRouter()


def _default_access_levels(requested: list[str] | None) -> list[str]:
    if requested is None:
        return ["all_employees"]
    return requested


@router.post("/retrieve", response_model=RetrieveResponse)
async def retrieve(request: RetrieveRequest) -> RetrieveResponse:
    start = time.time()

    if not request.query or not request.query.strip():
        raise HTTPException(status_code=422, detail="query must be a non-empty string")

    filters = request.filters or RetrieveRequest.model_fields["filters"].default
    if filters is None:
        from app.api.schemas import RetrieveFilter

        filters = RetrieveFilter()

    access_levels = _default_access_levels(filters.access_levels)
    include_archived = filters.include_archived
    departments = filters.departments
    updated_after = filters.updated_after

    # Get embedding for the query
    from app.ingestion.embed import embed_texts

    query_embedding = (await embed_texts([request.query]))[0]

    async with async_session() as session:
        # Build base chunk query with vector similarity
        stmt = (
            select(Chunk, Document)
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.access_level.in_(access_levels))
            .where(Chunk.embedding.is_not(None))
            .order_by(Chunk.embedding.cosine_distance(query_embedding))  # type: ignore[arg-type]
            .limit(request.top_k)
        )

        if not include_archived:
            stmt = stmt.where(Document.superseded_by.is_(None))

        if departments:
            stmt = stmt.where(Chunk.department.in_(departments))

        if updated_after:
            stmt = stmt.where(Chunk.updated_at > updated_after)

        result = await session.execute(stmt)
        rows = result.all()

        results: list[RetrieveResultItem] = []
        seen_chunk_ids: set[str] = set()

        for chunk, doc in rows:
            chunk_id_str = str(chunk.id)
            if chunk_id_str in seen_chunk_ids:
                continue
            seen_chunk_ids.add(chunk_id_str)

            # Compute cosine similarity score (1 - distance)
            # We can't easily get the computed distance from SQLAlchemy here,
            # so we'll compute it manually
            emb = chunk.embedding
            if emb is not None:
                import numpy as np

                q_vec = np.array(query_embedding)
                c_vec = np.array(emb)
                # Cosine similarity = dot / (norm_a * norm_b)
                norm_q = np.linalg.norm(q_vec)
                norm_c = np.linalg.norm(c_vec)
                score = float(np.dot(q_vec, c_vec) / (norm_q * norm_c)) if norm_q > 0 and norm_c > 0 else 0.0
            else:
                score = 0.0

            results.append(
                RetrieveResultItem(
                    chunk_id=chunk_id_str,
                    document_id=str(doc.id),
                    document_filename=doc.filename,
                    section_heading=chunk.section_heading or "",
                    page_number=chunk.page_number,
                    version=chunk.version,
                    text=chunk.text,
                    score=round(score, 6),
                    match_sources=["vector"],
                    access_level=chunk.access_level,
                )
            )

        # Sort by score descending
        results.sort(key=lambda x: x.score, reverse=True)

        took_ms = int((time.time() - start) * 1000)

        return RetrieveResponse(
            query=request.query,
            took_ms=took_ms,
            results=results,
        )
