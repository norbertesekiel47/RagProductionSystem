from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.schemas import ChunkQuestionItem, ChunkResponse
from app.db import async_session
from app.models.chunk import Chunk

router = APIRouter()


@router.get("/chunks/{chunk_id}", response_model=ChunkResponse)
async def get_chunk(chunk_id: str) -> ChunkResponse:
    try:
        parsed_id = uuid.UUID(chunk_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid chunk id") from exc

    async with async_session() as session:
        stmt = select(Chunk).where(Chunk.id == parsed_id)
        result = await session.execute(stmt)
        chunk = result.scalar_one_or_none()

        if chunk is None:
            raise HTTPException(status_code=404, detail="Chunk not found")

        questions = [
            ChunkQuestionItem(id=str(q.id), question=q.question)
            for q in (chunk.questions or [])
        ]

        return ChunkResponse(
            id=str(chunk.id),
            document_id=str(chunk.document_id),
            chunk_index=chunk.chunk_index,
            text=chunk.text,
            token_count=chunk.token_count,
            chunk_type=chunk.chunk_type,
            section_heading=chunk.section_heading or "",
            page_number=chunk.page_number,
            summary=chunk.summary,
            keywords=chunk.keywords,
            questions=questions,
            embedding_dim=1536,
            has_embedding=chunk.embedding is not None,
            department=chunk.department,
            access_level=chunk.access_level,
            version=chunk.version,
            created_at=chunk.created_at,
            updated_at=chunk.updated_at,
        )
