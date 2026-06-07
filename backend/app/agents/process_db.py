from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from app.db import async_session
from app.models.process_state import ProcessState


async def record_step(
    query_log_id: uuid.UUID,
    agent_name: str,
    step: int,
    input_data: dict[str, Any],
    output_data: dict[str, Any],
) -> ProcessState:
    async with async_session() as session:
        state = ProcessState(
            query_log_id=query_log_id,
            agent_name=agent_name,
            step=step,
            input_json=input_data,
            output_json=output_data,
        )
        session.add(state)
        await session.commit()
        await session.refresh(state)
        return state


async def read_trace(query_log_id: uuid.UUID) -> list[ProcessState]:
    async with async_session() as session:
        result = await session.execute(
            select(ProcessState)
            .where(ProcessState.query_log_id == query_log_id)
            .order_by(ProcessState.step.asc())
        )
        return list(result.scalars().all())
