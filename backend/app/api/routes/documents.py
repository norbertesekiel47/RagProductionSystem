from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.schemas import DocumentItem, DocumentListResponse
from app.db import async_session
from app.models.document import Document

router = APIRouter()


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    limit: int = Query(20, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    include_archived: bool = Query(False),
) -> DocumentListResponse:
    async with async_session() as session:
        # Base query
        base_stmt = select(Document)
        if not include_archived:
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
        )
