from __future__ import annotations

import uuid

import pytest
from app.retrieval import reranker as reranker_module
from app.retrieval.reranker import get_reranker_status, rerank


@pytest.mark.asyncio
async def test_rerank_degrades_gracefully_without_model():
    """When no reranker model is loaded, rerank falls back to input ordering."""
    from unittest.mock import patch

    candidates = [
        (uuid.UUID(int=1), "first chunk", 0.5),
        (uuid.UUID(int=2), "second chunk", 0.8),
        (uuid.UUID(int=3), "third chunk", 0.3),
    ]
    with patch.object(reranker_module, "_load_reranker", return_value=None):
        result = await rerank("query", candidates, top_k=2)
    assert len(result) == 2
    # Should be ordered by current_score descending
    assert result[0][0] == uuid.UUID(int=2)
    assert result[1][0] == uuid.UUID(int=1)


def test_get_reranker_status_returns_tuple():
    """get_reranker_status returns a (bool, str|None) tuple."""
    ready, error = get_reranker_status()
    assert isinstance(ready, bool)
    assert error is None or isinstance(error, str)
