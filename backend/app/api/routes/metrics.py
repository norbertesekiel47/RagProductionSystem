from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from app.agents.process_db import read_trace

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
