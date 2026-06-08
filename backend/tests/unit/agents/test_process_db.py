from __future__ import annotations

import uuid

import pytest
from app.agents import process_db
from app.db import async_session
from app.models.process_state import ProcessState
from app.models.query_log import QueryLog
from sqlalchemy import select, text


async def _seed_query_log(qid: uuid.UUID) -> None:
    """Insert a minimal query_logs row so process_states FK succeeds."""
    async with async_session() as session:
        log = QueryLog(
            id=qid,
            query_text="test",
            status="answered",
            response_text="test",
        )
        session.add(log)
        await session.commit()


@pytest.mark.asyncio
async def test_process_state_table_exists() -> None:
    async with async_session() as session:
        result = await session.execute(
            text(
                "SELECT column_name, data_type "
                "FROM information_schema.columns "
                "WHERE table_name = 'process_states'"
            )
        )
        rows = {row[0]: row[1] for row in result.all()}
        assert "id" in rows
        assert "query_log_id" in rows
        assert "agent_name" in rows
        assert "step" in rows
        assert "input_json" in rows
        assert "output_json" in rows
        assert "created_at" in rows


@pytest.mark.asyncio
async def test_process_state_model_round_trip() -> None:
    qid = uuid.uuid4()
    await _seed_query_log(qid)
    async with async_session() as session:
        state = ProcessState(
            query_log_id=qid,
            agent_name="retrieval_agent",
            step=1,
            input_json={"query": "test"},
            output_json={"chunks": []},
        )
        session.add(state)
        await session.commit()

        result = await session.execute(
            select(ProcessState).where(ProcessState.id == state.id)
        )
        loaded = result.scalar_one()
        assert loaded.query_log_id == qid
        assert loaded.agent_name == "retrieval_agent"
        assert loaded.step == 1
        assert loaded.input_json == {"query": "test"}
        assert loaded.output_json == {"chunks": []}

        await session.delete(loaded)
        await session.commit()


@pytest.mark.asyncio
async def test_process_state_indexes_exist() -> None:
    async with async_session() as session:
        result = await session.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'process_states'"
            )
        )
        indexes = {row[0] for row in result.all()}
        assert "ix_process_states_query_log_id" in indexes
        assert "ix_process_states_query_log_id_step" in indexes


@pytest.mark.asyncio
async def test_record_step_and_read_trace() -> None:
    qid = uuid.uuid4()
    await _seed_query_log(qid)
    await process_db.record_step(
        query_log_id=qid,
        agent_name="retrieval_agent",
        step=0,
        input_data={"query": "find leave policy"},
        output_data={"chunks": ["chunk1", "chunk2"]},
    )
    await process_db.record_step(
        query_log_id=qid,
        agent_name="synthesis_agent",
        step=1,
        input_data={"chunks": ["chunk1", "chunk2"]},
        output_data={"answer": "California gives 16 weeks."},
    )

    trace = await process_db.read_trace(qid)
    assert len(trace) == 2
    assert trace[0].agent_name == "retrieval_agent"
    assert trace[0].step == 0
    assert trace[0].input_json == {"query": "find leave policy"}
    assert trace[0].output_json == {"chunks": ["chunk1", "chunk2"]}
    assert trace[1].agent_name == "synthesis_agent"
    assert trace[1].step == 1
    assert trace[1].input_json == {"chunks": ["chunk1", "chunk2"]}
    assert trace[1].output_json == {"answer": "California gives 16 weeks."}

    # Clean up
    async with async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_read_trace_empty() -> None:
    qid = uuid.uuid4()
    trace = await process_db.read_trace(qid)
    assert trace == []
