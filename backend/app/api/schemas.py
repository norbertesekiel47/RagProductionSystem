from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class IngestResponse(BaseModel):
    document_id: str
    status: str
    chunk_count: int
    error: str | None = None


class DocumentChainItem(BaseModel):
    id: str
    version: int
    superseded_by: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentItem(BaseModel):
    id: str
    source_uri: str
    filename: str
    content_hash: str
    version: int
    superseded_by: str | None = None
    department: str | None = None
    access_level: str
    created_at: datetime
    updated_at: datetime
    ingest_status: str | None = None
    version_chain: list[DocumentChainItem] | None = None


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
    version: int
    created_at: datetime
    updated_at: datetime


class ChunkListResponse(BaseModel):
    items: list[ChunkResponse]
    limit: int
    offset: int
    total: int
    next_offset: int | None = None


class RetrieveFilter(BaseModel):
    departments: list[str] | None = None
    access_levels: list[str] | None = None
    updated_after: datetime | None = None
    include_superseded: bool = False


class RetrieveRequest(BaseModel):
    query: str
    top_k: int = Field(default=10, ge=1, le=1000)
    filters: RetrieveFilter | None = None
    rerank: bool = True


class RetrieveResultItem(BaseModel):
    chunk_id: str
    document_id: str
    document_filename: str
    section_heading: str
    page_number: int | None = None
    version: int
    text: str
    score: float
    match_sources: list[str]
    access_level: str


class RetrieveResponse(BaseModel):
    query: str
    took_ms: int
    results: list[RetrieveResultItem]
