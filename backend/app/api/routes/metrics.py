from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import desc, func, select

from app.agents.process_db import read_trace
from app.api.schemas import DevSeedQueryLogsRequest
from app.config import settings
from app.db import async_session
from app.models.evaluation import Evaluation
from app.models.query_log import QueryLog

router = APIRouter()


@router.get("/metrics/queries/{query_log_id}/agent-trace")
async def get_agent_trace(query_log_id: str) -> list[dict[str, Any]]:
    """Return ordered process_states entries for a query_log_id."""
    try:
        qid = uuid.UUID(query_log_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid query_log_id format") from exc

    trace_rows = await read_trace(qid)
    return [
        {
            "agent_name": row.agent_name,
            "step": row.step,
            "input": row.input_json,
            "output": row.output_json,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in trace_rows
    ]


def _query_log_to_dict(row: QueryLog) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "query_text": row.query_text,
        "plan_json": row.plan_json,
        "retrieved_chunk_ids": [str(cid) for cid in (row.retrieved_chunk_ids or [])],
        "response_text": row.response_text,
        "validation_json": row.validation_json,
        "latency_ms": row.latency_ms,
        "token_usage_json": row.token_usage_json,
        "cost_usd": float(row.cost_usd) if row.cost_usd is not None else None,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/metrics")
async def get_metrics(window: str = "24h") -> dict[str, Any]:
    """Return aggregate metrics for the specified time window."""
    if window == "24h":
        since = datetime.utcnow() - timedelta(hours=24)
    elif window == "7d":
        since = datetime.utcnow() - timedelta(days=7)
    else:
        raise HTTPException(status_code=400, detail="window must be 24h or 7d")

    async with async_session() as session:
        # Query count
        count_stmt = (
            select(func.count())
            .select_from(QueryLog)
            .where(QueryLog.created_at >= since)
        )
        query_count = (await session.execute(count_stmt)).scalar_one() or 0

        # Refusal count
        refusal_stmt = (
            select(func.count())
            .select_from(QueryLog)
            .where(QueryLog.created_at >= since)
            .where(QueryLog.status == "refused")
        )
        refusal_count = (await session.execute(refusal_stmt)).scalar_one() or 0

        # Avg latency
        avg_latency_stmt = (
            select(func.avg(QueryLog.latency_ms))
            .select_from(QueryLog)
            .where(QueryLog.created_at >= since)
            .where(QueryLog.latency_ms.is_not(None))
        )
        avg_latency = (await session.execute(avg_latency_stmt)).scalar_one()

        # Total cost
        cost_stmt = (
            select(func.sum(QueryLog.cost_usd))
            .select_from(QueryLog)
            .where(QueryLog.created_at >= since)
            .where(QueryLog.cost_usd.is_not(None))
        )
        total_cost = (await session.execute(cost_stmt)).scalar_one()

        # Percentiles (approximate via ordered subquery)
        latencies_stmt = (
            select(QueryLog.latency_ms)
            .select_from(QueryLog)
            .where(QueryLog.created_at >= since)
            .where(QueryLog.latency_ms.is_not(None))
            .order_by(QueryLog.latency_ms)
        )
        lat_rows = list((await session.execute(latencies_stmt)).scalars().all())
        n = len(lat_rows)
        p50 = lat_rows[n // 2] if n > 0 else None
        p95 = lat_rows[int(n * 0.95)] if n > 0 else None
        p99 = lat_rows[int(n * 0.99)] if n > 0 else None

        # Average faithfulness from evaluations
        faithfulness_stmt = (
            select(func.avg(Evaluation.score))
            .select_from(Evaluation)
            .join(QueryLog, Evaluation.query_log_id == QueryLog.id)
            .where(QueryLog.created_at >= since)
            .where(Evaluation.judge_name == "faithfulness")
        )
        avg_faithfulness = (await session.execute(faithfulness_stmt)).scalar_one()

    return {
        "window": window,
        "query_count": query_count,
        "refusal_rate": (refusal_count / query_count) if query_count > 0 else 0.0,
        "avg_latency_ms": round(float(avg_latency), 2) if avg_latency is not None else None,
        "latency_p50_ms": p50,
        "latency_p95_ms": p95,
        "latency_p99_ms": p99,
        "total_cost_usd": round(float(total_cost), 5) if total_cost is not None else 0.0,
        "avg_faithfulness": round(float(avg_faithfulness), 3) if avg_faithfulness is not None else None,
    }


@router.get("/metrics/queries")
async def list_query_logs(
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
) -> dict[str, Any]:
    """List recent query log entries with full payload."""
    async with async_session() as session:
        stmt = select(QueryLog)
        if status is not None:
            stmt = stmt.where(QueryLog.status == status)
        stmt = stmt.order_by(desc(QueryLog.created_at)).limit(limit).offset(offset)
        result = await session.execute(stmt)
        rows = list(result.scalars().all())

        # Count total
        count_stmt = select(func.count()).select_from(QueryLog)
        if status is not None:
            count_stmt = count_stmt.where(QueryLog.status == status)
        count_result = await session.execute(count_stmt)
        total = count_result.scalar_one() or 0

    return {
        "items": [_query_log_to_dict(row) for row in rows],
        "limit": limit,
        "offset": offset,
        "total": total,
    }


@router.get("/metrics/queries/{query_log_id}")
async def get_query_log(query_log_id: str) -> dict[str, Any]:
    """Return a single query log entry with full payload."""
    try:
        qid = uuid.UUID(query_log_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid query_log_id format") from exc

    async with async_session() as session:
        result = await session.execute(select(QueryLog).where(QueryLog.id == qid))
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Query log not found")

    return {
        "id": str(row.id),
        "query_text": row.query_text,
        "plan_json": row.plan_json,
        "retrieved_chunk_ids": [str(cid) for cid in (row.retrieved_chunk_ids or [])],
        "response_text": row.response_text,
        "validation_json": row.validation_json,
        "latency_ms": row.latency_ms,
        "token_usage_json": row.token_usage_json,
        "cost_usd": float(row.cost_usd) if row.cost_usd is not None else None,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/dev/seed-query-logs")
async def seed_query_logs(request: DevSeedQueryLogsRequest) -> dict[str, Any]:
    """Seed synthetic query log rows (dev-only)."""
    if not settings.DEV_MODE:
        raise HTTPException(status_code=403, detail="This endpoint is only available in dev mode")

    async with async_session() as session:
        for item in request.items:
            log = QueryLog(
                query_text=item.query_text,
                status=item.status,
                response_text=item.response_text,
                plan_json=item.plan_json,
                retrieved_chunk_ids=[uuid.UUID(cid) for cid in (item.retrieved_chunk_ids or [])] or None,
                validation_json=item.validation_json,
                latency_ms=item.latency_ms,
                token_usage_json=item.token_usage_json,
                cost_usd=item.cost_usd,
                created_at=datetime.fromisoformat(item.created_at) if item.created_at else datetime.utcnow(),
            )
            session.add(log)
        await session.commit()

    return {"seeded": len(request.items)}


@router.get("/metrics/queries/{query_log_id}/evaluations")
async def get_evaluations(query_log_id: str) -> list[dict[str, Any]]:
    """Return evaluations for a query log."""
    try:
        qid = uuid.UUID(query_log_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid query_log_id format") from exc

    async with async_session() as session:
        stmt = select(Evaluation).where(Evaluation.query_log_id == qid)
        result = await session.execute(stmt)
        rows = list(result.scalars().all())

    return [
        {
            "id": str(row.id),
            "judge_name": row.judge_name,
            "score": float(row.score),
            "verdict": row.verdict,
            "rationale": row.rationale,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
