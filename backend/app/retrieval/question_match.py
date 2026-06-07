from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select

from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.question import ChunkQuestion


async def question_match(
    query_embedding: list[float],
    top_k: int,
    *,
    access_levels: list[str] | None = None,
    departments: list[str] | None = None,
    updated_after: datetime | None = None,
    include_superseded: bool = False,
) -> list[tuple[uuid.UUID, float]]:
    """Return list of (chunk_id, similarity_score) from question embeddings."""
    levels = access_levels if access_levels is not None else ["all_employees"]

    async with async_session() as session:
        stmt = (
            select(ChunkQuestion, Chunk)
            .join(Chunk, ChunkQuestion.chunk_id == Chunk.id)
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.access_level.in_(levels))
            .where(ChunkQuestion.embedding.is_not(None))
            .order_by(ChunkQuestion.embedding.cosine_distance(query_embedding))  # type: ignore[arg-type]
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
        seen_chunks: set[uuid.UUID] = set()

        for question, chunk in rows:
            if chunk.id in seen_chunks:
                continue
            seen_chunks.add(chunk.id)

            emb = question.embedding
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

        return results
