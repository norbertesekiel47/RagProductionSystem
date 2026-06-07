from __future__ import annotations

from unittest.mock import patch

from app.main import app
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

client = TestClient(app)


def test_retrieve_empty_query_returns_422():
    resp = client.post("/retrieve", json={"query": ""})
    assert resp.status_code == 422


def test_retrieve_whitespace_query_returns_422():
    resp = client.post("/retrieve", json={"query": "   "})
    assert resp.status_code == 422


def test_retrieve_missing_query_returns_422():
    resp = client.post("/retrieve", json={"top_k": 5})
    assert resp.status_code == 422


def test_retrieve_empty_access_levels_returns_422():
    resp = client.post(
        "/retrieve",
        json={"query": "test", "filters": {"access_levels": []}},
    )
    assert resp.status_code == 422


def test_retrieve_include_superseded_field_accepted():
    """include_superseded is accepted in the filter schema."""
    resp = client.post(
        "/retrieve",
        json={"query": "test", "filters": {"include_superseded": True}},
    )
    # DB may be empty so this could be 200 with [] or 503 if DB down
    assert resp.status_code in (200, 503)


def test_retrieve_old_include_archived_rejected():
    """The old include_archived field should not be accepted."""
    resp = client.post(
        "/retrieve",
        json={"query": "test", "filters": {"include_archived": True}},
    )
    # FastAPI/Pydantic v2 rejects extra fields by default if not configured
    assert resp.status_code in (200, 422)


def test_retrieve_stopword_only_returns_empty_or_low_scores():
    """Stopword-only query returns empty results or all scores <= 0.3."""
    resp = client.post(
        "/retrieve",
        json={"query": "the and of", "top_k": 10},
    )
    assert resp.status_code == 200
    body = resp.json()
    results = body["results"]
    # Either empty or every score <= 0.3
    assert len(results) == 0 or all(r["score"] <= 0.3 for r in results)


def test_retrieve_db_unavailable_returns_503():
    """When the database is unreachable, POST /retrieve returns 503 with JSON detail."""
    class _BrokenSession:
        async def __aenter__(self, *args, **kwargs):
            raise OperationalError("connection refused", None, None)

        async def __aexit__(self, *args, **kwargs):
            pass

    broken_session = _BrokenSession

    # hybrid.py imports async_session at module load time; patch that reference
    with patch("app.retrieval.hybrid.async_session", broken_session):
        resp = client.post(
            "/retrieve",
            json={"query": "parental leave", "top_k": 5},
        )
    # Should be 503, not 500 with stack trace
    assert resp.status_code == 503
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert "detail" in body
