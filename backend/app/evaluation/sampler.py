"""Background judge sampling after query execution."""

from __future__ import annotations

import random
import uuid
from typing import Any

import structlog

from app.config import settings
from app.db import async_session
from app.evaluation.judges import run_judges
from app.models.evaluation import Evaluation

logger = structlog.get_logger(__name__)


async def _sample_and_judge(
    query_log_id: str,
    query_text: str,
    answer: str,
    chunks: list[dict[str, Any]] | None,
    force: bool = False,
) -> None:
    """Run all five judges and persist evaluations for a query log."""
    rate = settings.JUDGE_SAMPLE_RATE
    if not force and (rate <= 0 or random.random() > rate):
        return

    all_judges = ["faithfulness", "relevance", "completeness", "conciseness", "tone"]
    try:
        results = await run_judges(
            query=query_text,
            answer=answer,
            chunks=chunks,
            judges=all_judges,
        )
    except Exception as exc:
        logger.error("judge_sampling_failed", query_log_id=query_log_id, error=str(exc))
        return

    try:
        async with async_session() as session:
            for result in results:
                ev = Evaluation(
                    query_log_id=uuid.UUID(query_log_id),
                    judge_name=result["judge_name"],
                    score=result["score"],
                    verdict=result["verdict"],
                    rationale=result["rationale"],
                )
                session.add(ev)
            await session.commit()
        logger.info("judge_sampling_succeeded", query_log_id=query_log_id, judges=[r["judge_name"] for r in results])
    except Exception as exc:
        logger.error("evaluation_persist_failed", query_log_id=query_log_id, error=str(exc))


async def trigger_judge_sampling(
    query_log_id: str,
    query_text: str,
    answer: str,
    chunks: list[dict[str, Any]] | None,
    force: bool = False,
) -> None:
    """Entry point to trigger background judge sampling.

    In FastAPI this is passed to BackgroundTasks.add_task.
    """
    await _sample_and_judge(query_log_id, query_text, answer, chunks, force)
