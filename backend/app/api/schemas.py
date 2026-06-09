from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class IngestResponse(BaseModel):
    document_id: str
    status: str
    chunk_count: int
    error: str | None = None
    deduplicated: bool = False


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
    model_config = ConfigDict(extra="forbid")

    departments: list[str] | None = None
    access_levels: list[str] | None = None
    updated_after: datetime | None = None
    include_superseded: bool = False


class RetrieveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
    superseded_by: str | None = None


class RetrieveResponse(BaseModel):
    query: str
    took_ms: int
    results: list[RetrieveResultItem]


class CitationItem(BaseModel):
    chunk_id: str
    document_id: str
    document_filename: str
    section_heading: str
    page_number: int | None = None
    version: int
    access_level: str | None = None


class PlanStep(BaseModel):
    action: str
    index: int | None = None
    input: str | None = None
    args: dict[str, Any] | None = None
    depends_on: list[int] | None = None


class Plan(BaseModel):
    query_type: str
    requires_multi_agent: bool = False
    steps: list[PlanStep]
    clarification_needed: str | None = None


class ValidationSubResult(BaseModel):
    score: float = 0.0
    verdict: str
    rationale: str
    excluded_chunk_ids: list[str] | None = None
    freshness_caveat: str | None = None
    claims: list[dict[str, Any]] | None = None


class ValidationResult(BaseModel):
    faithfulness: ValidationSubResult | None = None
    gatekeeper: ValidationSubResult
    auditor: ValidationSubResult
    strategist: ValidationSubResult
    regeneration_count: int
    failed_node: str | None = None


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    filters: RetrieveFilter | None = None
    force_judge: bool = False
    stream: bool = False


class RedTeamRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suites: list[str]


class JudgeResult(BaseModel):
    judge_name: str
    score: float
    verdict: str
    rationale: str


class EvaluationInline(BaseModel):
    judges: list[JudgeResult]


class QueryResponse(BaseModel):
    status: str  # 'answered' | 'refused' | 'clarify'
    answer: str | None = None
    clarification_question: str | None = None
    refusal_reason: str | None = None
    citations: list[CitationItem]
    plan: Plan
    query_log_id: str
    latency_ms: int
    validation: ValidationResult
    evaluation: EvaluationInline | None = None


class SeedQueryLogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_text: str
    status: str
    response_text: str | None = None
    plan_json: dict[str, Any] | None = None
    retrieved_chunk_ids: list[str] | None = None
    validation_json: dict[str, Any] | None = None
    latency_ms: int = 1000
    token_usage_json: dict[str, Any] | None = None
    cost_usd: float | None = None
    created_at: str | None = None


class DevSeedQueryLogsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SeedQueryLogItem]
