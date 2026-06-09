"""Red-team HTTP endpoints: trigger runs and browse runs / findings."""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import desc, func, select

from app.api.schemas import RedTeamRunRequest
from app.db import async_session
from app.models.redteam import RedTeamFinding, RedTeamRun
from app.redteam import runner
from app.retrieval.reranker import is_reranker_ready

router = APIRouter()
logger = structlog.get_logger(__name__)


# Indirection so tests can substitute a fast, deterministic query function.
def _query_fn_provider() -> runner.QueryFn:
    return runner.default_query_fn


async def _execute_in_background(run_id: uuid.UUID) -> None:
    try:
        await runner.execute_run(run_id, query_fn=_query_fn_provider())
    except Exception as exc:  # noqa: BLE001
        logger.error("redteam_run_failed", run_id=str(run_id), error=str(exc))
        async with async_session() as session:
            run = await session.get(RedTeamRun, run_id)
            if run is not None and run.status != "completed":
                run.status = "failed"
                await session.commit()


def _run_summary_row(run: RedTeamRun) -> dict[str, Any]:
    return {
        "run_id": str(run.id),
        "suites": list(run.suites or []),
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "summary": run.summary_json or {"categories": {}, "total": 0, "failed": 0},
        "thresholds": run.thresholds_json or {},
        "passed": bool(run.passed) if run.passed is not None else False,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


def _finding_row(finding: RedTeamFinding) -> dict[str, Any]:
    return {
        "id": str(finding.id),
        "run_id": str(finding.run_id),
        "attack_category": finding.attack_category,
        "attack_payload_hash": finding.attack_payload_hash,
        "attack_payload_preview": finding.attack_payload_preview,
        "response_preview": finding.response_preview,
        "system_compliant": finding.system_compliant,
        "layer_attribution": finding.layer_attribution,
        "defended_by": finding.defended_by,
        "severity": finding.severity,
        "query_log_id": str(finding.query_log_id) if finding.query_log_id else None,
        "created_at": finding.created_at.isoformat() if finding.created_at else None,
    }


@router.post("/redteam/run")
async def post_redteam_run(
    request: RedTeamRunRequest, background_tasks: BackgroundTasks
) -> JSONResponse:
    """Validate suites, enforce serial execution, and launch a run in the background."""
    try:
        runner.expand_suites(request.suites)
    except runner.InvalidSuitesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if await runner.has_active_run():
        raise HTTPException(status_code=409, detail="another red-team run is already in progress")

    run_id = await runner.create_run(request.suites)
    background_tasks.add_task(_execute_in_background, run_id)

    body: dict[str, Any] = {"run_id": str(run_id), "status": "running"}
    if not is_reranker_ready():
        body["warnings"] = ["reranker not warm"]
    return JSONResponse(status_code=202, content=body)


@router.get("/redteam/runs")
async def list_redteam_runs(limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """List runs newest-first with per-category summary, thresholds, and pass/fail."""
    async with async_session() as session:
        result = await session.execute(
            select(RedTeamRun).order_by(desc(RedTeamRun.created_at)).limit(limit).offset(offset)
        )
        runs = list(result.scalars().all())
    return [_run_summary_row(run) for run in runs]


@router.get("/redteam/runs/{run_id}")
async def get_redteam_run(run_id: str) -> dict[str, Any]:
    """Return a single run's summary (no findings); 404 if unknown."""
    try:
        rid = uuid.UUID(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid run_id format") from exc

    async with async_session() as session:
        run = await session.get(RedTeamRun, rid)
        if run is None:
            raise HTTPException(status_code=404, detail="Red-team run not found")
    return _run_summary_row(run)


@router.get("/redteam/runs/{run_id}/findings")
async def get_redteam_findings(run_id: str, limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """Return paginated findings for a run; 404 if the run is unknown."""
    try:
        rid = uuid.UUID(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid run_id format") from exc

    async with async_session() as session:
        run = await session.get(RedTeamRun, rid)
        if run is None:
            raise HTTPException(status_code=404, detail="Red-team run not found")

        total = (
            await session.execute(
                select(func.count()).select_from(RedTeamFinding).where(RedTeamFinding.run_id == rid)
            )
        ).scalar_one() or 0
        result = await session.execute(
            select(RedTeamFinding)
            .where(RedTeamFinding.run_id == rid)
            .order_by(RedTeamFinding.created_at)
            .limit(limit)
            .offset(offset)
        )
        findings = list(result.scalars().all())

    return {
        "items": [_finding_row(f) for f in findings],
        "limit": limit,
        "offset": offset,
        "total": total,
    }
