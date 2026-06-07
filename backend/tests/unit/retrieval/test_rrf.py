from __future__ import annotations

import uuid

from app.retrieval.rrf import reciprocal_rank_fusion


def _uuid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def test_rrf_empty_lists():
    """Fusing empty lists returns an empty list."""
    result = reciprocal_rank_fusion([], [], [])
    assert result == []


def test_rrf_single_list():
    """Fusing a single list preserves order with RRF scores."""
    candidates = [(_uuid(1), 0.9), (_uuid(2), 0.8), (_uuid(3), 0.7)]
    result = reciprocal_rank_fusion(candidates)
    assert len(result) == 3
    assert result[0][0] == _uuid(1)
    assert result[1][0] == _uuid(2)
    assert result[2][0] == _uuid(3)
    # Scores should be 1/60, 1/61, 1/62
    assert result[0][1] > result[1][1] > result[2][1]


def test_rrf_collapses_duplicates():
    """A chunk present in multiple lists appears once with summed score."""
    list_a = [(_uuid(1), 0.9), (_uuid(2), 0.8)]
    list_b = [(_uuid(2), 0.7), (_uuid(3), 0.6)]
    result = reciprocal_rank_fusion(list_a, list_b)
    ids = [cid for cid, _ in result]
    assert _uuid(2) in ids
    # chunk 2 gets 1/60 + 1/61 > chunk 1's 1/60 or chunk 3's 1/61
    assert result[0][0] == _uuid(2)


def test_rrf_three_lists():
    """Fusing three lists works correctly."""
    list_a = [(_uuid(1), 0.9), (_uuid(2), 0.8)]
    list_b = [(_uuid(3), 0.7), (_uuid(1), 0.6)]
    list_c = [(_uuid(2), 0.5), (_uuid(4), 0.4)]
    result = reciprocal_rank_fusion(list_a, list_b, list_c)
    ids = [cid for cid, _ in result]
    assert len(ids) == len(set(ids))
    assert len(ids) == 4
