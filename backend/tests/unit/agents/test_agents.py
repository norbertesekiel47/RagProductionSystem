from __future__ import annotations

import asyncio
import time
import uuid
from unittest.mock import patch

import pytest
from app.agents import process_db
from app.agents.graph import run_multi_agent
from app.agents.retrieval_agent import retrieval_agent_node
from app.agents.summarization_agent import summarization_agent_node
from app.agents.synthesis_agent import synthesis_agent_node
from app.db import async_session
from app.models.query_log import QueryLog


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
async def test_retrieval_agent_records_step():
    """Retrieval agent records a step in process_states."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)
    state = {
        "query": "Compare California vs Texas parental leave",
        "query_log_id": str(qid),
        "plan": {"query_type": "multi_agent"},
        "sub_queries": ["California parental leave", "Texas parental leave"],
        "retrieved_chunks": [],
        "summaries": [],
        "calculations": [],
        "domain_insights": [],
        "final_answer": None,
        "citations": [],
        "status": "in_progress",
        "error": None,
    }

    with patch("app.agents.retrieval_agent.hybrid_retrieve_impl") as mock_hybrid:
        mock_hybrid.return_value = {
            "results": [
                {
                    "chunk_id": "c1",
                    "document_id": "d1",
                    "document_filename": "hr_policy.md",
                    "section_heading": "Parental Leave Policy",
                    "text": "California: 16 weeks",
                    "score": 0.9,
                    "match_sources": ["vector"],
                }
            ],
            "took_ms": 100,
        }
        await retrieval_agent_node(state)

    trace = await process_db.read_trace(qid)
    assert len(trace) == 1
    assert trace[0].agent_name == "retrieval_agent"
    assert trace[0].step == 0
    assert "sub_queries" in trace[0].input_json
    assert "results" in trace[0].output_json

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_summarization_agent_records_step():
    """Summarization agent records a step in process_states."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)
    state = {
        "query": "Compare California vs Texas parental leave",
        "query_log_id": str(qid),
        "plan": {"query_type": "multi_agent"},
        "sub_queries": ["California parental leave", "Texas parental leave"],
        "retrieved_chunks": [
            {
                "chunk_id": "c1",
                "document_id": "d1",
                "document_filename": "hr_policy.md",
                "section_heading": "Parental Leave Policy",
                "text": "California: 16 weeks",
                "score": 0.9,
                "match_sources": ["vector"],
            }
        ],
        "summaries": [],
        "calculations": [],
        "domain_insights": [],
        "final_answer": None,
        "citations": [],
        "status": "in_progress",
        "error": None,
    }

    await summarization_agent_node(state)

    trace = await process_db.read_trace(qid)
    assert len(trace) == 1
    assert trace[0].agent_name == "summarization_agent"
    assert trace[0].step == 1
    assert "chunk_count" in trace[0].input_json
    assert "summary" in trace[0].output_json

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_synthesis_agent_records_step():
    """Synthesis agent records a step in process_states."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)
    state = {
        "query": "Compare California vs Texas parental leave",
        "query_log_id": str(qid),
        "plan": {"query_type": "multi_agent"},
        "sub_queries": ["California parental leave", "Texas parental leave"],
        "retrieved_chunks": [
            {
                "chunk_id": "c1",
                "document_id": "d1",
                "document_filename": "hr_policy.md",
                "section_heading": "Parental Leave Policy",
                "text": "California: 16 weeks, Texas: 12 weeks",
                "score": 0.9,
                "match_sources": ["vector"],
            }
        ],
        "summaries": ["California offers 16 weeks of parental leave.", "Texas offers 12 weeks."],
        "calculations": [],
        "domain_insights": [],
        "final_answer": None,
        "citations": [],
        "status": "in_progress",
        "error": None,
    }

    with patch("app.agents.synthesis_agent.openai_client.chat_completion") as mock_chat:
        mock_chat.return_value = type(
            "Resp",
            (),
            {
                "choices": [
                    type(
                        "Choice",
                        (),
                        {
                            "message": type(
                                "Message", (), {"content": "California offers 16 weeks whereas Texas offers 12."}
                            )()
                        },
                    )()
                ]
            },
        )()
        await synthesis_agent_node(state)

    trace = await process_db.read_trace(qid)
    assert len(trace) == 1
    assert trace[0].agent_name == "synthesis_agent"
    assert trace[0].step == 4
    assert "chunk_count" in trace[0].input_json
    assert "final_answer" in trace[0].output_json

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_multi_agent_graph_runs_agents():
    """Full graph executes retrieval -> summarization -> synthesis and records steps."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)

    with patch("app.agents.retrieval_agent.hybrid_retrieve_impl") as mock_hybrid:
        mock_hybrid.return_value = {
            "results": [
                {
                    "chunk_id": "c1",
                    "document_id": "d1",
                    "document_filename": "hr_policy.md",
                    "section_heading": "Parental Leave Policy",
                    "text": "California: 16 weeks, Texas: 12 weeks",
                    "score": 0.9,
                    "match_sources": ["vector"],
                }
            ],
            "took_ms": 100,
        }
        with patch("app.agents.synthesis_agent.openai_client.chat_completion") as mock_chat:
            mock_chat.return_value = type(
                "Resp",
                (),
                {
                    "choices": [
                        type(
                            "Choice",
                            (),
                            {
                                "message": type(
                                    "Message",
                                    (),
                                    {"content": "California offers 16 weeks whereas Texas offers 12."},
                                )()
                            },
                        )()
                    ]
                },
            )()
            result = await run_multi_agent(
                query="Compare California vs Texas parental leave",
                query_log_id=str(qid),
                plan={"query_type": "multi_agent"},
                default_filters={"access_levels": ["all_employees"]},
            )

    assert result["status"] == "answered"
    assert result["final_answer"] is not None
    assert len(result["citations"]) > 0

    trace = await process_db.read_trace(qid)
    assert len(trace) >= 2
    agent_names = {t.agent_name for t in trace}
    assert "retrieval_agent" in agent_names
    assert "synthesis_agent" in agent_names

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_multi_agent_failure_graceful():
    """When retrieval fails, graph still returns a response with error recorded."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)

    with patch("app.agents.retrieval_agent.hybrid_retrieve_impl") as mock_hybrid:
        mock_hybrid.side_effect = Exception("DB timeout")
        result = await run_multi_agent(
            query="Compare California vs Texas parental leave",
            query_log_id=str(qid),
            plan={"query_type": "multi_agent"},
            default_filters={"access_levels": ["all_employees"]},
        )

    assert result["status"] in ("answered", "refused")
    assert result["error"] is not None

    trace = await process_db.read_trace(qid)
    assert len(trace) >= 1
    # Failed agent step has error output (retrieval records "errors" list)
    error_step = [t for t in trace if t.output_json and (t.output_json.get("error") or t.output_json.get("errors"))]
    assert len(error_step) >= 1

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_multi_agent_timeout_records_step_and_continues():
    """Slow agent node (>15s) times out, records error in process_states, graph continues."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)

    with patch("app.agents.retrieval_agent.hybrid_retrieve_impl") as mock_hybrid:
        # Simulate a slow retrieval that exceeds 15s timeout
        async def _slow_retrieve(*args, **kwargs):
            await asyncio.sleep(20)
            return {"results": [], "took_ms": 20000}

        mock_hybrid.side_effect = _slow_retrieve
        start = time.time()
        result = await run_multi_agent(
            query="Compare California vs Texas parental leave",
            query_log_id=str(qid),
            plan={"query_type": "multi_agent"},
            default_filters={"access_levels": ["all_employees"]},
        )
        elapsed = time.time() - start

    # Should not wait the full 20s; capped by per-step timeout + other agent time
    assert elapsed < 25, f"Expected timeout to cap elapsed time, but got {elapsed:.1f}s"

    # Result should be graceful
    assert result["status"] in ("answered", "refused")
    assert result["error"] is not None

    trace = await process_db.read_trace(qid)
    assert len(trace) >= 1
    # At least one step records a timeout error
    timeout_steps = [
        t for t in trace
        if "timeout" in (t.output_json.get("error") or "").lower()
        or "timed out" in (t.output_json.get("error") or "").lower()
    ]
    assert len(timeout_steps) >= 1, f"No timeout step found in trace: {[t.output_json for t in trace]}"

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()


@pytest.mark.asyncio
async def test_multi_agent_partial_timeout_continues():
    """Retrieval times out but synthesis still runs with empty chunks."""
    qid = uuid.uuid4()
    await _seed_query_log(qid)

    with patch("app.agents.retrieval_agent.hybrid_retrieve_impl") as mock_hybrid:
        async def _slow_retrieve(*args, **kwargs):
            await asyncio.sleep(20)
            return {"results": [], "took_ms": 20000}

        mock_hybrid.side_effect = _slow_retrieve
        with patch("app.agents.synthesis_agent.openai_client.chat_completion") as mock_chat:
            mock_chat.return_value = type(
                "Resp",
                (),
                {
                    "choices": [
                        type(
                            "Choice",
                            (),
                            {
                                "message": type(
                                    "Message",
                                    (),
                                    {"content": "I cannot answer this from the available documents."},
                                )()
                            },
                        )()
                    ]
                },
            )()
            _result = await run_multi_agent(
                query="Compare California vs Texas parental leave",
                query_log_id=str(qid),
                plan={"query_type": "multi_agent"},
                default_filters={"access_levels": ["all_employees"]},
            )

    # Synthesis agent should still have run despite retrieval timeout
    trace = await process_db.read_trace(qid)
    agent_names = {t.agent_name for t in trace}
    assert "synthesis_agent" in agent_names, f"synthesis_agent not in trace: {agent_names}"

    # Cleanup
    async with process_db.async_session() as session:
        for row in trace:
            await session.delete(row)
        await session.commit()
