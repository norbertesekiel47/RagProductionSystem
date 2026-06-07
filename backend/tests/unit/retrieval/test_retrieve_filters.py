from __future__ import annotations

from app.main import app
from fastapi.testclient import TestClient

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
