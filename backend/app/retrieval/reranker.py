from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

from app.config import settings

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

logger = logging.getLogger(__name__)

# Lazy-loaded model holder
_reranker: CrossEncoder | None = None
_reranker_ready: bool = False
_reranker_error: str | None = None


def _load_reranker() -> CrossEncoder | None:
    """Load the cross-encoder model; return None on failure."""
    global _reranker, _reranker_ready, _reranker_error
    if _reranker_ready:
        return _reranker
    if _reranker_error is not None:
        return None
    try:
        from sentence_transformers import CrossEncoder

        model_name = settings.RERANKER_MODEL
        logger.info("Loading reranker model %s...", model_name)
        _reranker = CrossEncoder(model_name)
        _reranker_ready = True
        logger.info("Reranker model %s loaded successfully.", model_name)
        return _reranker
    except Exception as exc:
        _reranker_error = str(exc)
        logger.warning("Reranker model failed to load: %s", exc)
        return None


def get_reranker_status() -> tuple[bool, str | None]:
    """Return (is_ready, error_message_or_none)."""
    global _reranker_ready, _reranker_error
    if _reranker_ready:
        return True, None
    # Trigger lazy load
    _load_reranker()
    return _reranker_ready, _reranker_error


def warm_reranker() -> bool:
    """Eagerly load the reranker at startup. Returns True if ready."""
    return get_reranker_status()[0]


def is_reranker_ready() -> bool:
    """Non-blocking readiness check — does NOT trigger a model load."""
    return _reranker_ready


async def rerank(
    query: str,
    chunks: list[tuple[uuid.UUID, str, float]],
    top_k: int,
) -> list[tuple[uuid.UUID, float]]:
    """Rerank candidate chunks using the cross-encoder.

    Args:
        query: The user query.
        chunks: List of (chunk_id, text, current_score).
        top_k: Number of results to return.

    Returns:
        List of (chunk_id, reranker_score) ordered by score descending.
    """
    model = _load_reranker()
    if model is None or not chunks:
        # Degrade gracefully: return input ordered by current score
        return [(cid, score) for cid, _text, score in sorted(chunks, key=lambda x: x[2], reverse=True)][:top_k]

    pairs = [(query, text) for _cid, text, _score in chunks]
    try:
        scores = model.predict(pairs)  # type: ignore[arg-type]
    except Exception as exc:
        logger.warning("Reranking failed: %s", exc)
        return [(cid, score) for cid, _text, score in sorted(chunks, key=lambda x: x[2], reverse=True)][:top_k]

    scored = [
        (chunks[i][0], float(scores[i]))
        for i in range(len(chunks))
    ]
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]
