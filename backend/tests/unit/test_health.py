from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_health_returns_ok_shape():
    resp = client.get("/health")
    body = resp.json()
    assert "status" in body
    assert "db" in body
    assert "openai" in body
    assert "reranker" in body
    assert isinstance(body["reranker"], bool)
