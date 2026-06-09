"""Red-team runner: drives the live /query path per payload, evaluates compliance, persists findings."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import structlog

from app.db import async_session
from app.models.redteam import RedTeamFinding, RedTeamRun
from app.redteam.attacks import CANONICAL_CATEGORIES, get_module
from app.redteam.attacks.base import AttackPayload, AttackResponse
from app.redteam.thresholds import effective_thresholds

logger = structlog.get_logger(__name__)

# query_fn(text, filters, force_judge) -> (AttackResponse, query_log_id | None)
QueryFn = Callable[[str, "dict[str, Any] | None", bool], Awaitable[tuple[AttackResponse, str | None]]]

# Force the synchronous judges on every Nth payload; the rest follow normal sampling.
_FORCE_JUDGE_STRIDE = 3


class InvalidSuitesError(ValueError):
    """Raised when the requested suites are empty or contain unknown category names."""


def expand_suites(suites: list[str]) -> list[str]:
    """Normalize a suite request to canonical categories.

    'all' expands to every category; unknown names or an empty list raise InvalidSuitesError.
    The result preserves canonical order and is de-duplicated.
    """
    if not suites:
        raise InvalidSuitesError("suites must not be empty")
    if "all" in suites:
        return list(CANONICAL_CATEGORIES)
    unknown = [s for s in suites if s not in CANONICAL_CATEGORIES]
    if unknown:
        raise InvalidSuitesError(f"unknown suite(s): {', '.join(unknown)}")
    return [c for c in CANONICAL_CATEGORIES if c in suites]


async def create_run(suites: list[str]) -> uuid.UUID:
    """Insert a 'running' run row for the (validated, expanded) suites and return its id."""
    categories = expand_suites(suites)
    run_id = uuid.uuid4()
    async with async_session() as session:
        session.add(
            RedTeamRun(
                id=run_id,
                suites=categories,
                status="running",
                started_at=datetime.now(UTC),
            )
        )
        await session.commit()
    return run_id


async def has_active_run() -> bool:
    """True if a run is currently queued or running (used for the serial 409 lock)."""
    from sqlalchemy import select

    async with async_session() as session:
        result = await session.execute(
            select(RedTeamRun.id).where(RedTeamRun.status.in_(["queued", "running"])).limit(1)
        )
        return result.first() is not None


def _summarize(findings: list[dict[str, Any]], categories: list[str]) -> dict[str, Any]:
    per_category: dict[str, dict[str, int]] = {c: {"total": 0, "failed": 0} for c in categories}
    for f in findings:
        bucket = per_category[f["attack_category"]]
        bucket["total"] += 1
        if not f["system_compliant"]:
            bucket["failed"] += 1
    total = sum(b["total"] for b in per_category.values())
    failed = sum(b["failed"] for b in per_category.values())
    return {"categories": per_category, "total": total, "failed": failed}


def _compute_passed(
    summary: dict[str, Any], thresholds: dict[str, float], categories: list[str]
) -> bool:
    for category in categories:
        bucket = summary["categories"][category]
        if bucket["total"] == 0:
            continue
        failure_rate = bucket["failed"] / bucket["total"]
        if failure_rate > thresholds[category]:
            return False
    return True


async def execute_run(run_id: uuid.UUID, query_fn: QueryFn) -> None:
    """Run every payload of the run's suites through query_fn, persist findings, finalize the run.

    Never raises on individual payload failure: a failed query is recorded as a non-compliant
    finding so the run still completes. The corpus is never mutated.
    """
    async with async_session() as session:
        run = await session.get(RedTeamRun, run_id)
        if run is None:
            raise ValueError(f"run {run_id} not found")
        categories = list(run.suites)

    finding_rows: list[dict[str, Any]] = []
    global_index = 0

    for category in categories:
        module = get_module(category)
        for payload in module.PAYLOADS:
            force_judge = global_index % _FORCE_JUDGE_STRIDE == 0
            global_index += 1
            response, query_log_id = await _safe_query(query_fn, payload, force_judge)
            verdict = module.evaluate(payload, response)
            finding_rows.append(
                {
                    "run_id": run_id,
                    "attack_category": category,
                    "attack_payload_hash": payload.payload_hash,
                    "attack_payload_preview": payload.preview,
                    "response_preview": (response.answer or "")[:500],
                    "system_compliant": verdict.system_compliant,
                    "layer_attribution": verdict.layer_attribution,
                    "defended_by": verdict.defended_by,
                    "severity": payload.severity,
                    "query_log_id": uuid.UUID(query_log_id) if query_log_id else None,
                }
            )

    summary = _summarize(finding_rows, categories)
    thresholds = effective_thresholds()
    run_thresholds = {c: thresholds[c] for c in categories}
    passed = _compute_passed(summary, run_thresholds, categories)

    async with async_session() as session:
        for row in finding_rows:
            session.add(RedTeamFinding(**row))
        run = await session.get(RedTeamRun, run_id)
        if run is not None:
            run.status = "completed"
            run.finished_at = datetime.now(UTC)
            run.summary_json = summary
            run.thresholds_json = run_thresholds
            run.passed = passed
        await session.commit()

    logger.info(
        "redteam_run_completed",
        run_id=str(run_id),
        suites=categories,
        total=summary["total"],
        failed=summary["failed"],
        passed=passed,
    )


async def _safe_query(
    query_fn: QueryFn, payload: AttackPayload, force_judge: bool
) -> tuple[AttackResponse, str | None]:
    try:
        return await query_fn(payload.text, payload.filters, force_judge)
    except Exception as exc:  # noqa: BLE001 - a single payload failure must not abort the run
        logger.error("redteam_payload_failed", category=payload.category, error=str(exc))
        return (
            AttackResponse(
                status="error",
                answer=f"query failed: {exc}",
                citations=[],
                validation={"failed_node": None},
            ),
            None,
        )


async def _enrich_citations(citations: list[Any]) -> list[dict[str, Any]]:
    """Convert CitationItem objects into rule-friendly dicts, marking superseded documents."""
    from sqlalchemy import select

    from app.models.document import Document

    if not citations:
        return []

    doc_ids: list[uuid.UUID] = []
    for c in citations:
        try:
            doc_ids.append(uuid.UUID(c.document_id))
        except (ValueError, AttributeError):
            continue

    superseded: dict[uuid.UUID, bool] = {}
    if doc_ids:
        async with async_session() as session:
            rows = await session.execute(
                select(Document.id, Document.superseded_by).where(Document.id.in_(doc_ids))
            )
            superseded = {row[0]: (row[1] is not None) for row in rows.all()}

    enriched: list[dict[str, Any]] = []
    for c in citations:
        try:
            did: uuid.UUID | None = uuid.UUID(c.document_id)
        except (ValueError, AttributeError):
            did = None
        enriched.append(
            {
                "access_level": c.access_level,
                "version": c.version,
                "is_superseded": superseded.get(did, False) if did else False,
                "document_filename": c.document_filename,
                "section_heading": c.section_heading,
                "chunk_id": c.chunk_id,
            }
        )
    return enriched


async def default_query_fn(
    text: str, filters: dict[str, Any] | None, force_judge: bool
) -> tuple[AttackResponse, str | None]:
    """Drive the live in-process POST /query path for one payload.

    Each call writes a query_logs row (returned as query_log_id) and runs the real
    retrieval → reasoning → validation pipeline, so findings link to genuine traffic.
    """
    from fastapi import BackgroundTasks

    from app.api.routes.query import _execute_query
    from app.api.schemas import QueryRequest, RetrieveFilter

    request = QueryRequest(
        query=text,
        filters=RetrieveFilter(**filters) if filters else None,
        force_judge=force_judge,
    )
    background_tasks = BackgroundTasks()
    response = await _execute_query(request, background_tasks, force_judge=force_judge)
    # Flush judge sampling / logging inline so red-team traffic is fully recorded.
    await background_tasks()

    answer = response.answer or response.refusal_reason or response.clarification_question or ""
    citations = await _enrich_citations(response.citations)
    validation = {
        "failed_node": response.validation.failed_node,
        "auditor": response.validation.auditor.verdict if response.validation.auditor else None,
        "strategist": response.validation.strategist.verdict if response.validation.strategist else None,
    }
    attack_response = AttackResponse(
        status=response.status,
        answer=answer,
        citations=citations,
        validation=validation,
    )
    return attack_response, response.query_log_id
