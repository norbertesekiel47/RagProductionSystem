from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from app.retrieval import bm25_search as bm25_module
from app.retrieval.bm25_search import bm25_search, invalidate_bm25_cache


@pytest.mark.asyncio
async def test_bm25_search_empty_cache_builds_empty_corpus():
    """With no corpus cached and no DB rows, BM25 returns an empty list."""
    invalidate_bm25_cache()
    with patch.object(bm25_module, "_build_corpus", new_callable=AsyncMock) as mock_build:
        mock_build.return_value = None
        # After _build_corpus runs (mocked), the cache is still None because
        # the mock doesn't populate it. So bm25_search should return [].
        result = await bm25_search("test query", top_k=5)
        assert result == []
        mock_build.assert_awaited_once()


def test_invalidate_bm25_cache_clears_state():
    """invalidate_bm25_cache resets all module-level state."""
    import rank_bm25

    # Manually populate cache to test invalidation via module attributes
    bm25_module._corpus_bm25 = rank_bm25.BM25Okapi([["test"]])
    bm25_module._corpus_chunk_ids = [uuid.uuid4()]
    bm25_module._corpus_tokenized = [["test"]]

    invalidate_bm25_cache()
    assert bm25_module._corpus_bm25 is None
    assert bm25_module._corpus_chunk_ids == []
    assert bm25_module._corpus_tokenized == []


@pytest.mark.asyncio
async def test_bm25_rebuilds_for_different_filter_params():
    """Changing filter params (e.g. departments) must rebuild the BM25 corpus."""
    import rank_bm25

    invalidate_bm25_cache()
    # Simulate a populated cache from a prior search
    bm25_module._corpus_bm25 = rank_bm25.BM25Okapi([["test"]])
    bm25_module._corpus_chunk_ids = [uuid.uuid4()]
    bm25_module._corpus_tokenized = [["test"]]

    with patch.object(bm25_module, "_build_corpus", new_callable=AsyncMock) as mock_build:
        mock_build.return_value = None
        # Call with a department filter different from what built the cache
        await bm25_search("test", top_k=5, departments=["HR"])
        mock_build.assert_awaited_once()
