"""Retrieval metrics: precision@K, recall@K, MRR, NDCG against golden examples."""

from __future__ import annotations

import math
import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.golden_example import GoldenExample

logger = structlog.get_logger(__name__)


def precision_at_k(retrieved_ids: list[uuid.UUID], relevant_ids: set[uuid.UUID], k: int) -> float:
    """Compute precision@K."""
    if k <= 0:
        return 0.0
    top_k = retrieved_ids[:k]
    if not top_k:
        return 0.0
    relevant_found = sum(1 for rid in top_k if rid in relevant_ids)
    return relevant_found / len(top_k)


def recall_at_k(retrieved_ids: list[uuid.UUID], relevant_ids: set[uuid.UUID], k: int) -> float:
    """Compute recall@K."""
    if not relevant_ids:
        return 0.0
    top_k = retrieved_ids[:k]
    relevant_found = sum(1 for rid in top_k if rid in relevant_ids)
    return relevant_found / len(relevant_ids)


def mrr(retrieved_ids: list[uuid.UUID], relevant_ids: set[uuid.UUID]) -> float:
    """Compute Mean Reciprocal Rank."""
    for idx, rid in enumerate(retrieved_ids, start=1):
        if rid in relevant_ids:
            return 1.0 / idx
    return 0.0


def _dcg(scores: list[float]) -> float:
    """Compute DCG for a list of relevance scores at ranks 1..n."""
    return sum(
        (2 ** rel - 1) / math.log2(i + 1)
        for i, rel in enumerate(scores, start=1)
        if rel > 0
    )


def ndcg_at_k(retrieved_ids: list[uuid.UUID], relevant_ids: set[uuid.UUID], k: int) -> float:
    """Compute NDCG@K using binary relevance (1 if relevant, 0 otherwise)."""
    if k <= 0:
        return 0.0
    top_k = retrieved_ids[:k]
    if not top_k:
        return 0.0
    relevance_scores = [1.0 if rid in relevant_ids else 0.0 for rid in top_k]
    ideal_scores = sorted(relevance_scores, reverse=True)
    dcg_val = _dcg(relevance_scores)
    idcg_val = _dcg(ideal_scores)
    if idcg_val == 0.0:
        return 0.0
    return dcg_val / idcg_val


async def compute_golden_metrics(
    session: AsyncSession,
    retrieve_fn: Any,
    k_precision: int = 5,
    k_recall: int = 10,
    k_ndcg: int = 10,
) -> dict[str, Any]:
    """Compute retrieval metrics over all golden examples.

    retrieve_fn must be an async callable accepting (query: str, top_k: int)
    and returning a dict with a "results" list where each item has "chunk_id".
    """
    result = await session.execute(select(GoldenExample))
    examples = list(result.scalars().all())

    if not examples:
        return {
            "precision_at_5": 0.0,
            "recall_at_10": 0.0,
            "mrr": 0.0,
            "ndcg": 0.0,
            "golden_set_size": 0,
        }

    precision_scores: list[float] = []
    recall_scores: list[float] = []
    mrr_scores: list[float] = []
    ndcg_scores: list[float] = []

    for example in examples:
        relevant_ids = set(example.relevant_chunk_ids or [])
        if not relevant_ids:
            continue

        try:
            retrieve_result = await retrieve_fn(example.query, max(k_precision, k_recall, k_ndcg))
            results = retrieve_result.get("results", [])
            retrieved_ids = [uuid.UUID(r["chunk_id"]) for r in results if r.get("chunk_id")]
        except Exception as exc:
            logger.warning("golden_retrieve_failed", query=example.query, error=str(exc))
            continue

        precision_scores.append(precision_at_k(retrieved_ids, relevant_ids, k_precision))
        recall_scores.append(recall_at_k(retrieved_ids, relevant_ids, k_recall))
        mrr_scores.append(mrr(retrieved_ids, relevant_ids))
        ndcg_scores.append(ndcg_at_k(retrieved_ids, relevant_ids, k_ndcg))

    n = len(precision_scores)
    if n == 0:
        return {
            "precision_at_5": 0.0,
            "recall_at_10": 0.0,
            "mrr": 0.0,
            "ndcg": 0.0,
            "golden_set_size": len(examples),
        }

    return {
        "precision_at_5": round(sum(precision_scores) / n, 4),
        "recall_at_10": round(sum(recall_scores) / n, 4),
        "mrr": round(sum(mrr_scores) / n, 4),
        "ndcg": round(sum(ndcg_scores) / n, 4),
        "golden_set_size": len(examples),
    }
