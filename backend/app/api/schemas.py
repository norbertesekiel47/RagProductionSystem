from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class IngestResponse(BaseModel):
    document_id: str
    status: str
    chunk_count: int
    error: str | None = None


class DocumentItem(BaseModel):
    id: str
    source_uri: str
    filename: str
    content_hash: str
    version: str
    superseded_by: str | None = None
    department: str | None = None
    access_level: str
    created_at: datetime
    updated_at: datetime
    ingest_status: str | None = None


class DocumentListResponse(BaseModel):
    items: list[DocumentItem]
    limit: int
    offset: int
    total: int
    next_offset: int | None = None


class ChunkQuestionItem(BaseModel):
    id: str
    question: str


class ChunkResponse(BaseModel):
    id: str
    document_id: str
    chunk_index: int
    text: str
    token_count: int
    chunk_type: str
    section_heading: str
    page_number: int | None = None
    summary: str | None = None
    keywords: list[str] | None = None
    questions: list[ChunkQuestionItem] | None = None
    embedding_dim: int = 1536
    has_embedding: bool = True
    department: str | None = None
    access_level: str
    version: str
    created_at: datetime
    updated_at: datetime


class ChunkListResponse(BaseModel):
    items: list[ChunkResponse]
    limit: int
    offset: int
    total: int
    next_offset: int | None = None
