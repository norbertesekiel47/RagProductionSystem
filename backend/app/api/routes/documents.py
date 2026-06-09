from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    ChunkListResponse,
    ChunkQuestionItem,
    ChunkResponse,
    DocumentChainItem,
    DocumentItem,
    DocumentListResponse,
)
from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document

router = APIRouter()


async def _build_version_chain(session: AsyncSession, doc: Document) -> list[DocumentChainItem]:
    """Build a version chain for a document, including all versions ordered by created_at."""
    # Find the earliest version in the chain by following backwards
    # (there's no backwards pointer, so we find all docs with the same source_uri)
    stmt = (
        select(Document)
        .where(Document.source_uri == doc.source_uri)
        .order_by(Document.created_at.asc())
    )
    result = await session.execute(stmt)
    all_versions = result.scalars().all()

    chain: list[DocumentChainItem] = []
    for v in all_versions:
        chain.append(
            DocumentChainItem(
                id=str(v.id),
                version=v.version,
                superseded_by=str(v.superseded_by) if v.superseded_by else None,
                created_at=v.created_at,
                updated_at=v.updated_at,
            )
        )
    return chain


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    include_superseded: bool = Query(False),
) -> DocumentListResponse:
    async with async_session() as session:
        # Base query
        base_stmt = select(Document)
        if not include_superseded:
            base_stmt = base_stmt.where(Document.superseded_by.is_(None))

        # Count total
        count_stmt = select(func.count()).select_from(base_stmt.subquery())
        total_result = await session.execute(count_stmt)
        total = total_result.scalar() or 0

        # Fetch page
        page_stmt = (
            base_stmt.order_by(Document.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await session.execute(page_stmt)
        docs = result.scalars().all()

        items: list[DocumentItem] = []
        for doc in docs:
            items.append(
                DocumentItem(
                    id=str(doc.id),
                    source_uri=doc.source_uri,
                    filename=doc.filename,
                    content_hash=doc.content_hash,
                    version=doc.version,
                    superseded_by=str(doc.superseded_by) if doc.superseded_by else None,
                    department=doc.department,
                    access_level=doc.access_level,
                    created_at=doc.created_at,
                    updated_at=doc.updated_at,
                    ingest_status=doc.ingest_status,
                )
            )

        next_offset: int | None = offset + limit if offset + limit < total else None

        return DocumentListResponse(
            items=items,
            limit=limit,
            offset=offset,
            total=total,
            next_offset=next_offset,
        )


@router.get("/documents/{doc_id}", response_model=DocumentItem)
async def get_document(doc_id: str) -> DocumentItem:
    try:
        parsed_id = uuid.UUID(doc_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid document id") from exc

    async with async_session() as session:
        stmt = select(Document).where(Document.id == parsed_id)
        result = await session.execute(stmt)
        doc = result.scalar_one_or_none()

        if doc is None:
            raise HTTPException(status_code=404, detail="Document not found")

        version_chain = await _build_version_chain(session, doc)

        return DocumentItem(
            id=str(doc.id),
            source_uri=doc.source_uri,
            filename=doc.filename,
            content_hash=doc.content_hash,
            version=doc.version,
            superseded_by=str(doc.superseded_by) if doc.superseded_by else None,
            department=doc.department,
            access_level=doc.access_level,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
            ingest_status=doc.ingest_status,
            version_chain=version_chain,
        )


@router.get("/documents/{doc_id}/chunks", response_model=ChunkListResponse)
async def get_document_chunks(
    doc_id: str,
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> ChunkListResponse:
    try:
        parsed_id = uuid.UUID(doc_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid document id") from exc

    async with async_session() as session:
        # Verify document exists
        doc_stmt = select(Document).where(Document.id == parsed_id)
        doc_result = await session.execute(doc_stmt)
        doc = doc_result.scalar_one_or_none()
        if doc is None:
            raise HTTPException(status_code=404, detail="Document not found")

        # Count total chunks
        count_stmt = (
            select(func.count())
            .select_from(
                select(Chunk)
                .where(Chunk.document_id == parsed_id)
                .subquery()
            )
        )
        total_result = await session.execute(count_stmt)
        total = total_result.scalar() or 0

        # Fetch page
        chunk_stmt = (
            select(Chunk)
            .where(Chunk.document_id == parsed_id)
            .order_by(Chunk.chunk_index)
            .offset(offset)
            .limit(limit)
        )
        result = await session.execute(chunk_stmt)
        chunks = result.scalars().all()

        items: list[ChunkResponse] = []
        for chunk in chunks:
            questions = [
                ChunkQuestionItem(id=str(q.id), question=q.question)
                for q in (chunk.questions or [])
            ]
            items.append(
                ChunkResponse(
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
            )

        next_offset: int | None = offset + limit if offset + limit < total else None

        return ChunkListResponse(
            items=items,
            limit=limit,
            offset=offset,
            total=total,
            next_offset=next_offset,
        )
