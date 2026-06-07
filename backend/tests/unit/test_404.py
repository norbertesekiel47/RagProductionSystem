from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_unknown_route_returns_json_404():
    resp = client.get("/no-such-route")
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert "detail" in body


def test_unknown_post_route_returns_json_404():
    resp = client.post("/also-not-real")
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
