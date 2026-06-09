from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from fastapi import APIRouter, HTTPException
from sqlalchemy import desc, func, select, text

from app.agents.process_db import read_trace
from app.api.schemas import DevSeedQueryLogsRequest
from app.config import settings
from app.db import async_session
from app.evaluation.ragas_runner import run_ragas
from app.evaluation.retrieval_metrics import compute_golden_metrics
from app.models.evaluation import Evaluation
from app.models.query_log import QueryLog
from app.retrieval.hybrid import hybrid_retrieve

router = APIRouter()
logger = structlog.get_logger(__name__)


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


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@router.get("/metrics")
async def get_metrics(window: str = "24h") -> dict[str, Any]:
    """Return aggregate metrics for the specified time window."""
    if window == "24h":
        since = datetime.now(UTC) - timedelta(hours=24)
    elif window == "7d":
        since = datetime.now(UTC) - timedelta(days=7)
    else:
        raise HTTPException(status_code=400, detail="window must be 24h or 7d")

    # Single efficient CTE query to compute all aggregates at once
    sql = text("""
        WITH window_logs AS (
            SELECT latency_ms, cost_usd, status
            FROM query_logs
            WHERE created_at >= :since
        ),
        latencies AS (
            SELECT latency_ms,
                   row_number() OVER (ORDER BY latency_ms) - 1 AS rn,
                   count(*) OVER () AS cnt
            FROM window_logs
            WHERE latency_ms IS NOT NULL
        )
        SELECT
            (SELECT count(*) FROM window_logs) AS query_count,
            (SELECT count(*) FROM window_logs WHERE status = 'refused') AS refusal_count,
            (SELECT avg(latency_ms) FROM window_logs WHERE latency_ms IS NOT NULL) AS avg_latency,
            (SELECT sum(cost_usd) FROM window_logs WHERE cost_usd IS NOT NULL) AS total_cost,
            (SELECT latency_ms FROM latencies WHERE cnt > 0
             AND rn = greatest(0, (cnt - 1) / 2) LIMIT 1) AS p50,
            (SELECT latency_ms FROM latencies WHERE cnt > 0
             AND rn = greatest(0, floor((cnt - 1) * 0.95)) LIMIT 1) AS p95,
            (SELECT latency_ms FROM latencies WHERE cnt > 0
             AND rn = greatest(0, floor((cnt - 1) * 0.99)) LIMIT 1) AS p99,
            (SELECT avg(e.score)
             FROM evaluations e
             JOIN query_logs ql ON e.query_log_id = ql.id
             WHERE ql.created_at >= :since AND e.judge_name = 'faithfulness'
            ) AS avg_faithfulness
    """)

    async with async_session() as session:
        result = (await session.execute(sql, {"since": since})).mappings().one()

    query_count = int(result["query_count"] or 0)
    refusal_count = int(result["refusal_count"] or 0)
    avg_latency = _safe_float(result["avg_latency"])
    total_cost = _safe_float(result["total_cost"])
    p50 = int(result["p50"]) if result["p50"] is not None else None
    p95 = int(result["p95"]) if result["p95"] is not None else None
    p99 = int(result["p99"]) if result["p99"] is not None else None
    avg_faithfulness = _safe_float(result["avg_faithfulness"])

    return {
        "window": window,
        "query_count": query_count,
        "refusal_rate": (refusal_count / query_count) if query_count > 0 else 0.0,
        "avg_latency_ms": round(avg_latency, 2) if avg_latency is not None else None,
        "latency_p50_ms": p50,
        "latency_p95_ms": p95,
        "latency_p99_ms": p99,
        "total_cost_usd": round(total_cost, 5) if total_cost is not None else 0.0,
        "avg_faithfulness": round(avg_faithfulness, 3) if avg_faithfulness is not None else None,
    }


@router.get("/metrics/golden")
async def get_golden_metrics() -> dict[str, Any]:
    """Return retrieval-quality metrics computed over the golden test set."""
    async with async_session() as session:
        metrics = await compute_golden_metrics(
            session,
            retrieve_fn=lambda q, top_k: hybrid_retrieve(q, top_k=top_k, filters=None, rerank=True),
            k_precision=5,
            k_recall=10,
            k_ndcg=10,
        )
    return metrics


async def _ragas_query_runner(query: str) -> dict[str, Any]:
    """Run a query through hybrid retrieval and return answer + contexts for Ragas."""
    result = await hybrid_retrieve(query, top_k=10, filters=None, rerank=True)
    from typing import cast  # noqa: PLC0415
    raw_results = cast(list[dict[str, Any]], result.get("results", []))
    contexts = [r["text"] for r in raw_results]
    # Simple answer generation from contexts for ragas evaluation
    from app.llm.openai_client import openai_client
    context_block = "\n\n".join(f"[{i+1}] {c}" for i, c in enumerate(contexts))
    messages = [
        {
            "role": "system",
            "content": (
                "You are a helpful assistant that answers questions based ONLY on the provided documents.\n"
                "If the context does not contain enough information, say exactly:\n"
                "'I cannot answer this from the available documents.'"
            ),
        },
        {
            "role": "user",
            "content": f"Question: {query}\n\nContext:\n{context_block}\n\nAnswer the question concisely.",
        },
    ]
    resp = await openai_client.chat_completion(messages=messages, model=settings.GENERATION_MODEL)
    answer = resp.choices[0].message.content or ""
    return {"answer": answer, "contexts": contexts}


@router.post("/metrics/ragas")
async def post_ragas_metrics() -> dict[str, Any]:
    """Run Ragas evaluation over the golden test set."""
    async with async_session() as session:
        try:
            result = await run_ragas(session, _ragas_query_runner)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            logger.error("ragas_run_failed", error=str(exc))
            raise HTTPException(status_code=503, detail="Ragas evaluation failed") from exc

    return result


@router.get("/metrics/queries")
async def list_query_logs(
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    since: datetime | None = None,
) -> dict[str, Any]:
    """List recent query log entries with full payload."""
    async with async_session() as session:
        stmt = select(QueryLog)
        if status is not None:
            stmt = stmt.where(QueryLog.status == status)
        if since is not None:
            stmt = stmt.where(QueryLog.created_at >= since)
        stmt = stmt.order_by(desc(QueryLog.created_at)).limit(limit).offset(offset)
        result = await session.execute(stmt)
        rows = list(result.scalars().all())

        # Count total
        count_stmt = select(func.count()).select_from(QueryLog)
        if status is not None:
            count_stmt = count_stmt.where(QueryLog.status == status)
        if since is not None:
            count_stmt = count_stmt.where(QueryLog.created_at >= since)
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
                created_at=datetime.fromisoformat(item.created_at) if item.created_at else datetime.now(UTC),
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
