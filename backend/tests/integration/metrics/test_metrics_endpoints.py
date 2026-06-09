from __future__ import annotations

from datetime import datetime

import pytest
from app.config import settings
from app.db import async_session
from app.main import app
from fastapi.testclient import TestClient
from sqlalchemy import select

client = TestClient(app)


class TestMetrics:
    def test_metrics_shape(self):
        """GET /metrics returns expected keys and reasonable value types."""
        resp = client.get("/metrics")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        body = resp.json()
        assert body["window"] == "24h"
        assert isinstance(body["query_count"], int) and body["query_count"] >= 0
        assert isinstance(body["refusal_rate"], float) and 0.0 <= body["refusal_rate"] <= 1.0
        assert body["avg_latency_ms"] is None or isinstance(body["avg_latency_ms"], float)
        assert body["latency_p50_ms"] is None or isinstance(body["latency_p50_ms"], int)
        assert body["latency_p95_ms"] is None or isinstance(body["latency_p95_ms"], int)
        assert body["latency_p99_ms"] is None or isinstance(body["latency_p99_ms"], int)
        assert isinstance(body["total_cost_usd"], float) and body["total_cost_usd"] >= 0.0
        assert body["avg_faithfulness"] is None or isinstance(body["avg_faithfulness"], float)

    def test_metrics_7d_window(self):
        """GET /metrics?window=7d returns 200 with same shape."""
        resp = client.get("/metrics?window=7d")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        body = resp.json()
        assert body["window"] == "7d"
        assert isinstance(body["query_count"], int)

    def test_metrics_invalid_window_returns_400(self):
        resp = client.get("/metrics?window=1y")
        assert resp.status_code == 400
        assert "detail" in resp.json()


class TestGoldenMetrics:
    def test_golden_metrics_shape(self):
        """GET /metrics/golden returns expected shape with golden_set_size >= 1."""
        resp = client.get("/metrics/golden")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        body = resp.json()
        assert isinstance(body["golden_set_size"], int) and body["golden_set_size"] >= 1
        assert isinstance(body["precision_at_5"], float)
        assert isinstance(body["recall_at_10"], float)
        assert isinstance(body["mrr"], float)
        assert isinstance(body["ndcg"], float)
        assert 0.0 <= body["precision_at_5"] <= 1.0
        assert 0.0 <= body["recall_at_10"] <= 1.0
        assert 0.0 <= body["mrr"] <= 1.0
        assert 0.0 <= body["ndcg"] <= 1.0


class TestQueryLogsList:
    def test_list_queries_limit_5(self):
        """GET /metrics/queries?limit=5 returns <=5 rows newest-first."""
        resp = client.get("/metrics/queries?limit=5")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        body = resp.json()
        items = body["items"]
        assert len(items) <= 5
        assert body["limit"] == 5
        assert body["total"] >= 0

        # Verify newest-first ordering
        if len(items) >= 2:
            timestamps = [datetime.fromisoformat(i["created_at"]) for i in items]
            assert timestamps == sorted(timestamps, reverse=True)

        for item in items:
            assert "id" in item
            assert "query_text" in item
            assert "status" in item
            assert "latency_ms" in item

    def test_list_queries_status_refused(self):
        """GET /metrics/queries?status=refused returns only refused rows."""
        resp = client.get("/metrics/queries?status=refused")
        assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.json()}"
        body = resp.json()
        items = body["items"]
        assert body["total"] >= 0
        for item in items:
            assert item["status"] == "refused"

    def test_list_queries_pagination(self):
        """GET /metrics/queries?limit=2&offset=0 returns different rows from offset=2."""
        resp1 = client.get("/metrics/queries?limit=2&offset=0")
        assert resp1.status_code == 200
        body1 = resp1.json()

        resp2 = client.get("/metrics/queries?limit=2&offset=2")
        assert resp2.status_code == 200
        body2 = resp2.json()

        ids1 = {i["id"] for i in body1["items"]}
        ids2 = {i["id"] for i in body2["items"]}
        # Should be disjoint if there are >=4 rows
        if len(ids1) == 2 and len(ids2) == 2:
            assert ids1.isdisjoint(ids2)


class TestSeedQueryLogs:
    def test_seed_query_logs_and_metrics_reflect(self, monkeypatch):
        """POST /dev/seed-query-logs seeds rows and GET /metrics reflects them."""
        monkeypatch.setattr(settings, "DEV_MODE", True)

        # Get baseline counts
        baseline_resp = client.get("/metrics")
        assert baseline_resp.status_code == 200
        baseline = baseline_resp.json()
        baseline_count = baseline["query_count"]

        # Seed synthetic query logs
        seed_payload = {
            "items": [
                {
                    "query_text": "Test seed query 1",
                    "status": "answered",
                    "response_text": "Answer 1",
                    "latency_ms": 500,
                    "cost_usd": 0.001,
                },
                {
                    "query_text": "Test seed query 2",
                    "status": "refused",
                    "response_text": "I cannot answer this from the available documents.",
                    "latency_ms": 300,
                    "cost_usd": 0.0005,
                },
            ]
        }
        seed_resp = client.post("/dev/seed-query-logs", json=seed_payload)
        assert seed_resp.status_code == 200, f"Unexpected status {seed_resp.status_code}: {seed_resp.json()}"
        assert seed_resp.json()["seeded"] == 2

        # Verify metrics reflect new rows
        metrics_resp = client.get("/metrics")
        assert metrics_resp.status_code == 200
        metrics = metrics_resp.json()
        assert metrics["query_count"] == baseline_count + 2

        # Verify refused status filter sees seeded refused row
        refused_resp = client.get("/metrics/queries?status=refused&limit=1000")
        assert refused_resp.status_code == 200
        refused_body = refused_resp.json()
        refused_queries = [i["query_text"] for i in refused_body["items"] if i["query_text"].startswith("Test seed")]
        assert "Test seed query 2" in refused_queries

        # Verify answered status filter sees seeded answered row
        answered_resp = client.get("/metrics/queries?status=answered&limit=1000")
        assert answered_resp.status_code == 200
        answered_body = answered_resp.json()
        answered_queries = [i["query_text"] for i in answered_body["items"] if i["query_text"].startswith("Test seed")]
        assert "Test seed query 1" in answered_queries

        # Clean up seeded rows to avoid polluting other tests
        self._delete_seed_queries()

    def _delete_seed_queries(self):
        import asyncio

        async def _cleanup():
            async with async_session() as session:
                from app.models.query_log import QueryLog

                result = await session.execute(
                    select(QueryLog).where(QueryLog.query_text.in_(["Test seed query 1", "Test seed query 2"]))
                )
                rows = result.scalars().all()
                for row in rows:
                    await session.delete(row)
                await session.commit()

        asyncio.run(_cleanup())


class TestQueryLogDetail:
    def test_get_query_log_by_id(self):
        """GET /metrics/queries/{id} returns the same shape as list items."""
        list_resp = client.get("/metrics/queries?limit=1")
        assert list_resp.status_code == 200
        items = list_resp.json()["items"]
        if not items:
            pytest.skip("No query logs available for detail test")

        qid = items[0]["id"]
        detail_resp = client.get(f"/metrics/queries/{qid}")
        assert detail_resp.status_code == 200, f"Unexpected status {detail_resp.status_code}: {detail_resp.json()}"
        detail = detail_resp.json()
        assert detail["id"] == qid
        assert "query_text" in detail
        assert "status" in detail
        assert "latency_ms" in detail

    def test_get_query_log_invalid_id_returns_400(self):
        resp = client.get("/metrics/queries/not-a-uuid")
        assert resp.status_code == 400
        assert "detail" in resp.json()

    def test_get_query_log_unknown_id_returns_404(self):
        fake_id = "00000000-0000-0000-0000-000000000000"
        resp = client.get(f"/metrics/queries/{fake_id}")
        assert resp.status_code == 404
        assert "detail" in resp.json()


class TestEvaluationsEndpoint:
    def test_get_evaluations_shape(self):
        """GET /metrics/queries/{id}/evaluations returns list with expected keys."""
        list_resp = client.get("/metrics/queries?limit=5")
        assert list_resp.status_code == 200
        items = list_resp.json()["items"]
        if not items:
            pytest.skip("No query logs available for evaluations test")

        # Try a few query logs until we find one with evaluations
        for item in items:
            qid = item["id"]
            eval_resp = client.get(f"/metrics/queries/{qid}/evaluations")
            assert eval_resp.status_code == 200
            evaluations = eval_resp.json()
            if evaluations:
                for ev in evaluations:
                    assert "id" in ev
                    assert "judge_name" in ev
                    assert "score" in ev
                    assert "verdict" in ev
                    assert "rationale" in ev
                    assert "created_at" in ev
                    assert 0.0 <= ev["score"] <= 1.0
                    assert ev["verdict"] in {"pass", "warn", "fail"}
                return

        pytest.skip("No query logs with evaluations found")
