from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select

from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document


async def vector_search(
    query_embedding: list[float],
    top_k: int,
    *,
    access_levels: list[str] | None = None,
    departments: list[str] | None = None,
    updated_after: datetime | None = None,
    include_superseded: bool = False,
) -> list[tuple[uuid.UUID, float]]:
    """Return list of (chunk_id, similarity_score) ordered by score descending."""
    levels = access_levels if access_levels is not None else ["all_employees"]

    async with async_session() as session:
        stmt = (
            select(Chunk, Document)
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.access_level.in_(levels))
            .where(Chunk.embedding.is_not(None))
            .order_by(Chunk.embedding.cosine_distance(query_embedding))  # type: ignore[arg-type]
            .limit(top_k)
        )

        if not include_superseded:
            stmt = stmt.where(Document.superseded_by.is_(None))

        if departments:
            stmt = stmt.where(Chunk.department.in_(departments))

        if updated_after:
            stmt = stmt.where(Chunk.updated_at > updated_after)

        result = await session.execute(stmt)
        rows = result.all()

        results: list[tuple[uuid.UUID, float]] = []
        for chunk, _doc in rows:
            emb = chunk.embedding
            if emb is not None:
                import numpy as np

                q_vec = np.array(query_embedding)
                c_vec = np.array(emb)
                norm_q = float(np.linalg.norm(q_vec))
                norm_c = float(np.linalg.norm(c_vec))
                score = float(np.dot(q_vec, c_vec) / (norm_q * norm_c)) if norm_q > 0 and norm_c > 0 else 0.0
            else:
                score = 0.0
            results.append((chunk.id, score))

        # Already ordered by distance ascending, so similarity descending
        return results
