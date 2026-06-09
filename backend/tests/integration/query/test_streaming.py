"""Integration test for the /query SSE streaming path (one real pipeline run)."""

from __future__ import annotations

import json

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        lines = block.split("\n")
        event = next((ln[len("event: "):] for ln in lines if ln.startswith("event: ")), None)
        data = next((ln[len("data: "):] for ln in lines if ln.startswith("data: ")), None)
        if event:
            events.append((event, json.loads(data) if data else {}))
    return events


def test_stream_query_emits_event_stream():
    resp = client.post("/query", json={"query": "What is the refund window?", "stream": True})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse(resp.text)
    token_events = [e for e in events if e[0] == "token"]
    done_events = [e for e in events if e[0] == "done"]

    assert len(done_events) == 1
    done = done_events[0][1]
    assert done["status"] in {"answered", "refused", "clarify"}
    assert done["query_log_id"]

    # Streamed tokens reconstruct the visible answer text.
    streamed = "".join(e[1]["text"] for e in token_events)
    visible = done.get("answer") or done.get("refusal_reason") or done.get("clarification_question") or ""
    assert streamed == visible


def test_non_stream_query_still_returns_json():
    resp = client.post("/query", json={"query": "What is the refund window?"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert body["status"] in {"answered", "refused", "clarify"}
    assert "query_log_id" in body
