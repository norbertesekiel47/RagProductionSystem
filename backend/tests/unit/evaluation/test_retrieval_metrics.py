from __future__ import annotations

import math
import uuid
from unittest.mock import AsyncMock

import pytest
from app.evaluation.retrieval_metrics import (
    compute_golden_metrics,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)

_U1 = uuid.UUID("11111111-1111-1111-1111-111111111111")
_U2 = uuid.UUID("22222222-2222-2222-2222-222222222222")
_U3 = uuid.UUID("33333333-3333-3333-3333-333333333333")


class TestPrecisionAtK:
    def test_known_sets(self):
        """precision@3 with 2 relevant out of 3 retrieved = 0.666..."""
        relevant = {_U1, _U2}
        retrieved = [_U1, _U3, _U2]
        assert precision_at_k(retrieved, relevant, 3) == pytest.approx(2 / 3)

    def test_k_zero_returns_zero(self):
        assert precision_at_k([_U1], {_U1}, 0) == 0.0

    def test_empty_retrieved(self):
        assert precision_at_k([], {_U1}, 5) == 0.0

    def test_all_relevant(self):
        ids = [_U1, _U2]
        assert precision_at_k(ids, set(ids), 2) == 1.0

    def test_none_relevant(self):
        assert precision_at_k([_U1], {_U2}, 1) == 0.0


class TestRecallAtK:
    def test_known_sets(self):
        """recall@3 with 2 relevant total, 2 found in top-3 = 1.0"""
        relevant = {_U1, _U2}
        retrieved = [_U1, _U3, _U2]
        assert recall_at_k(retrieved, relevant, 3) == 1.0

    def test_no_relevant_returns_zero(self):
        assert recall_at_k([_U1], set(), 5) == 0.0

    def test_partial_recall(self):
        relevant = {_U1, _U2}
        retrieved = [_U1]
        assert recall_at_k(retrieved, relevant, 1) == 0.5


class TestMRR:
    def test_first_relevant_at_rank_1(self):
        relevant = {_U1}
        retrieved = [_U1, _U2]
        assert mrr(retrieved, relevant) == 1.0

    def test_first_relevant_at_rank_3(self):
        relevant = {_U3}
        retrieved = [_U1, _U2, _U3]
        assert mrr(retrieved, relevant) == pytest.approx(1 / 3)

    def test_no_relevant_returns_zero(self):
        assert mrr([_U1], {_U2}) == 0.0


class TestNDCGAtK:
    def test_perfect_ranking(self):
        """All relevant at top: NDCG = 1.0"""
        relevant = {_U1, _U2}
        retrieved = [_U1, _U2, _U3]
        assert ndcg_at_k(retrieved, relevant, 3) == 1.0

    def test_imperfect_ranking(self):
        """Relevant items at rank 2 and 3; ideal would be rank 1 and 2."""
        relevant = {_U2, _U3}
        retrieved = [_U1, _U2, _U3]
        # actual DCG: 0/log2(2) + 1/log2(3) + 1/log2(4)
        # ideal DCG:   1/log2(2) + 1/log2(3) + 0/log2(4)
        dcg = 0.0 + 1.0 / math.log2(3) + 1.0 / math.log2(4)
        idcg = 1.0 / math.log2(2) + 1.0 / math.log2(3) + 0.0
        assert ndcg_at_k(retrieved, relevant, 3) == pytest.approx(dcg / idcg)

    def test_k_zero_returns_zero(self):
        assert ndcg_at_k([_U1], {_U1}, 0) == 0.0

    def test_empty_retrieved(self):
        assert ndcg_at_k([], {_U1}, 5) == 0.0


class TestComputeGoldenMetrics:
    async def test_mocks_retrieve_fn_and_session(self, monkeypatch):
        """compute_golden_metrics uses mocked session and retrieve_fn."""
        from unittest.mock import MagicMock

        from app.models.golden_example import GoldenExample

        ex1 = GoldenExample(
            id=uuid.uuid4(),
            query="Refund policy?",
            expected_answer="30 days.",
            relevant_chunk_ids=[uuid.UUID("11111111-1111-1111-1111-111111111111")],
        )
        ex2 = GoldenExample(
            id=uuid.uuid4(),
            query="Security policy?",
            expected_answer="Engineering only.",
            relevant_chunk_ids=[uuid.UUID("22222222-2222-2222-2222-222222222222")],
        )

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [ex1, ex2]

        mock_session = AsyncMock()
        mock_session.execute.return_value = mock_result

        async def fake_retrieve(query: str, top_k: int) -> dict:
            return {
                "results": [
                    {"chunk_id": "11111111-1111-1111-1111-111111111111"},
                    {"chunk_id": "22222222-2222-2222-2222-222222222222"},
                ]
            }

        metrics = await compute_golden_metrics(mock_session, fake_retrieve, k_precision=5, k_recall=10, k_ndcg=10)

        assert metrics["golden_set_size"] == 2
        # Each query returns 2 results but only 1 is relevant => precision=0.5 each
        assert metrics["precision_at_5"] == 0.5
        # Both relevant items are found within top-10 => recall=1.0 each
        assert metrics["recall_at_10"] == 1.0
        # ex1: MRR=1.0 (rank 1), ex2: MRR=0.5 (rank 2) => avg=0.75
        assert metrics["mrr"] == pytest.approx(0.75)
        # ex1: NDCG=1.0, ex2: NDCG=1/log2(3) => avg ≈ 0.8155 (rounded to 4dp by compute_golden_metrics)
        assert metrics["ndcg"] == round((1.0 + 1.0 / math.log2(3)) / 2, 4)

    async def test_empty_golden_set(self, monkeypatch):
        from unittest.mock import MagicMock

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []

        mock_session = AsyncMock()
        mock_session.execute.return_value = mock_result

        async def fake_retrieve(query: str, top_k: int) -> dict:
            return {"results": []}

        metrics = await compute_golden_metrics(mock_session, fake_retrieve)

        assert metrics["golden_set_size"] == 0
        assert metrics["precision_at_5"] == 0.0
        assert metrics["recall_at_10"] == 0.0
        assert metrics["mrr"] == 0.0
        assert metrics["ndcg"] == 0.0

    async def test_retrieve_fn_exception_skips_example(self, monkeypatch):
        from unittest.mock import MagicMock

        from app.models.golden_example import GoldenExample

        ex = GoldenExample(
            id=uuid.uuid4(),
            query="Refund policy?",
            expected_answer="30 days.",
            relevant_chunk_ids=[uuid.UUID("11111111-1111-1111-1111-111111111111")],
        )

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [ex]

        mock_session = AsyncMock()
        mock_session.execute.return_value = mock_result

        async def failing_retrieve(query: str, top_k: int) -> dict:
            raise RuntimeError("Retrieve failed")

        metrics = await compute_golden_metrics(mock_session, failing_retrieve)

        assert metrics["golden_set_size"] == 1
        assert metrics["precision_at_5"] == 0.0
        assert metrics["recall_at_10"] == 0.0
        assert metrics["mrr"] == 0.0
        assert metrics["ndcg"] == 0.0
