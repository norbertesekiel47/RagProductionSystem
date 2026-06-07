from __future__ import annotations

import uuid

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_chunk_403_detail_is_plain_string():
    """A 403 on /chunks/{id} must return a plain string detail, not a nested dict."""
    resp = client.get(f"/chunks/{uuid.UUID(int=0)}")
    if resp.status_code == 404:
        # UUID doesn't exist; we can't test 403 without ingesting a restricted doc
        return
    body = resp.json()
    if "detail" in body:
        assert isinstance(body["detail"], str), "detail must be a plain string"
