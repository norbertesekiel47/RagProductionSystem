from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import desc, func, select

from app.agents.process_db import read_trace
from app.db import async_session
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


@router.get("/metrics/queries")
async def list_query_logs(
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
) -> dict[str, Any]:
    """List recent query log entries."""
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
        "items": [
            {
                "id": str(row.id),
                "query_text": row.query_text,
                "status": row.status,
                "latency_ms": row.latency_ms,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ],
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
