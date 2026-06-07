from __future__ import annotations

import asyncio
import hashlib
import os
import tempfile
import uuid

import pytest
from app.db import async_session
from app.main import app
from app.models.chunk import Chunk
from app.models.document import Document
from fastapi.testclient import TestClient
from sqlalchemy import select

client = TestClient(app)


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


@pytest.fixture
def small_md_path():
    uid = _unique_suffix()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(
            f"# Overview {uid}\n\n"
            f"This is a short document used for testing the metadata enrichment pipeline ({uid}). "
            f"It contains multiple sentences so that the summarizer can produce a concise summary. "
            f"The pipeline extracts keywords and generates hypothetical questions for each chunk. "
            f"These questions help with retrieval and improve search accuracy across the corpus. "
            f"The system processes documents asynchronously and stores embeddings in a vector database. "
            f"Each chunk receives a structured summary that captures the main ideas clearly and briefly.\n"
        )
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def corpus_md_path():
    uid = _unique_suffix()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(
            f"# Parental Leave Policy {uid}\n\n"
            f"California employees are entitled to up to 16 weeks of parental leave. "
            f"Eligibility requires at least 12 months of service. "
            f"This applies to both birth and adoptive parents. "
            f"Benefits are calculated based on average weekly wages.\n\n"
            f"Texas employees receive up to 12 weeks under state guidelines. "
            f"New York provides up to 14 weeks with partial pay replacement. "
            f"Eligibility varies by state and employment duration.\n"
        )
        path = f.name
    yield path
    os.unlink(path)


class TestMetadataEnrichment:
    def test_chunk_enrichment_populated(self, small_md_path):
        with open(small_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("small.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]

        async def get_first_chunk_id():
            async with async_session() as session:
                result = await session.execute(
                    select(Chunk)
                    .where(Chunk.document_id == uuid.UUID(doc_id))
                    .order_by(Chunk.chunk_index)
                )
                chunk = result.scalars().first()
                return str(chunk.id) if chunk else None

        chunk_id = asyncio.run(get_first_chunk_id())
        assert chunk_id is not None

        resp = client.get(f"/chunks/{chunk_id}")
        assert resp.status_code == 200
        body = resp.json()

        assert "summary" in body
        assert body["summary"] is not None
        assert len(body["summary"]) > 0
        sentences = [s for s in body["summary"].replace("!", ".").replace("?", ".").split(".") if s.strip()]
        assert 2 <= len(sentences) <= 4

        assert "keywords" in body
        assert body["keywords"] is not None
        assert 5 <= len(body["keywords"]) <= 10
        keywords_lower = [k.lower() for k in body["keywords"]]
        assert len(keywords_lower) == len(set(keywords_lower)), "Keywords should be deduplicated"

        assert "questions" in body
        assert body["questions"] is not None
        assert 3 <= len(body["questions"]) <= 5
        for q in body["questions"]:
            assert "id" in q
            assert "question" in q
            assert q["question"].strip().endswith("?")
            assert len(q["question"].strip()) > 1
        questions_text = [q["question"].strip().lower().rstrip("?").strip() for q in body["questions"]]
        assert len(questions_text) == len(set(questions_text)), "Questions should be deduplicated"

        # Stable IDs across repeated GETs
        resp2 = client.get(f"/chunks/{chunk_id}")
        body2 = resp2.json()
        assert [q["id"] for q in body["questions"]] == [q["id"] for q in body2["questions"]]

        # No raw embedding vectors returned
        assert "embedding" not in body
        assert "embedding" not in body2

    def test_corpus_chunk_keywords_relevant(self, corpus_md_path):
        with open(corpus_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("corpus.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]

        async def get_chunks():
            async with async_session() as session:
                result = await session.execute(
                    select(Chunk)
                    .where(Chunk.document_id == uuid.UUID(doc_id))
                    .order_by(Chunk.chunk_index)
                )
                return result.scalars().all()

        chunks = asyncio.run(get_chunks())
        assert len(chunks) > 0

        found_ca_keyword = False
        for chunk in chunks:
            resp = client.get(f"/chunks/{chunk.id}")
            assert resp.status_code == 200
            body = resp.json()
            keywords_lower = [k.lower() for k in (body.get("keywords") or [])]
            if any(k in keywords_lower for k in ("parental leave", "california", "eligibility")):
                found_ca_keyword = True
            if chunk.chunk_index == 0:
                assert body.get("summary")
                assert 5 <= len(body.get("keywords") or []) <= 10
                assert 3 <= len(body.get("questions") or []) <= 5
        assert found_ca_keyword, "Expected a California-related keyword"

    def test_malformed_llm_fallback(self, monkeypatch):
        import app.ingestion.pipeline as pipeline_mod

        async def bad_summary(*args, **kwargs):
            raise Exception("mock malformed")

        async def bad_keywords(*args, **kwargs):
            raise Exception("mock malformed")

        async def bad_questions(*args, **kwargs):
            raise Exception("mock malformed")

        monkeypatch.setattr(pipeline_mod, "generate_summary", bad_summary)
        monkeypatch.setattr(pipeline_mod, "extract_keywords", bad_keywords)
        monkeypatch.setattr(pipeline_mod, "generate_questions", bad_questions)

        uid = _unique_suffix()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(f"A single short paragraph ({uid}).\n")
            path = f.name

        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("malformed.md", f, "text/markdown")})
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "done"
            assert body["chunk_count"] > 0

            doc_id = body["document_id"]

            async def get_first_chunk_id():
                async with async_session() as session:
                    result = await session.execute(
                        select(Chunk)
                        .where(Chunk.document_id == uuid.UUID(doc_id))
                        .order_by(Chunk.chunk_index)
                    )
                    chunk = result.scalars().first()
                    return str(chunk.id) if chunk else None

            chunk_id = asyncio.run(get_first_chunk_id())
            resp = client.get(f"/chunks/{chunk_id}")
            assert resp.status_code == 200
            body = resp.json()
            assert body.get("summary") == ""
            assert body.get("keywords") == []
            assert body.get("questions") == []
        finally:
            with open(path, "rb") as f:
                hash_val = hashlib.sha256(f.read()).hexdigest()
            os.unlink(path)
            async def cleanup():
                async with async_session() as session:
                    result = await session.execute(
                        select(Document).where(Document.content_hash == hash_val)
                    )
                    doc = result.scalar_one_or_none()
                    if doc:
                        chunk_result = await session.execute(
                            select(Chunk).where(Chunk.document_id == doc.id)
                        )
                        for chunk in chunk_result.scalars().all():
                            await session.delete(chunk)
                        await session.delete(doc)
                        await session.commit()
            asyncio.run(cleanup())
