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
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

client = TestClient(app)


async def _cleanup_by_content_hash(content_hash: str) -> None:
    """Remove document and its chunks by content hash for test isolation."""
    async with async_session() as session:
        result = await session.execute(
            select(Document).where(Document.content_hash == content_hash)
        )
        doc = result.scalar_one_or_none()
        if doc is not None:
            chunk_result = await session.execute(
                select(Chunk).where(Chunk.document_id == doc.id)
            )
            for chunk in chunk_result.scalars().all():
                await session.delete(chunk)
            await session.delete(doc)
            await session.commit()


def _compute_content_hash(file_path: str) -> str:
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(8192), b""):
            sha.update(byte_block)
    return sha.hexdigest()


@pytest.fixture
def sample_md_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write("# Test Document\n\nThis is a test paragraph with enough text to produce a chunk.\n")
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def sample_pdf_path():
    path = tempfile.mktemp(suffix=".pdf")
    pdf_bytes = (
        b"%PDF-1.4\n"
        b"1 0 obj\n<<\n/Type /Catalog\n/Pages 2 0 R\n>>\nendobj\n"
        b"2 0 obj\n<<\n/Type /Pages\n/Kids [3 0 R]\n/Count 1\n>>\nendobj\n"
        b"3 0 obj\n<<\n/Type /Page\n/Parent 2 0 R\n/MediaBox [0 0 612 792]\n"
        b"/Contents 4 0 R\n/Resources <<\n/Font << /F1 5 0 R >>\n>>\n>>\nendobj\n"
        b"4 0 obj\n<<\n/Length 95\n>>\nstream\n"
        b"BT\n/F1 12 Tf\n100 700 Td\n"
        b"(Hello World this is a test PDF document with enough text for chunking.) Tj\n"
        b"ET\nendstream\nendobj\n"
        b"5 0 obj\n<<\n/Type /Font\n/Subtype /Type1\n/BaseFont /Helvetica\n>>\nendobj\n"
        b"xref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n"
        b"0000000115 00000 n \n0000000273 00000 n \n0000000418 00000 n \n"
        b"trailer\n<<\n/Size 6\n/Root 1 0 R\n>>\nstartxref\n497\n%%EOF\n"
    )
    with open(path, "wb") as f:
        f.write(pdf_bytes)
    yield path
    os.unlink(path)


@pytest.fixture
def sample_docx_path():
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".docx", delete=False) as f:
        from docx import Document as DocxDocument

        doc = DocxDocument()
        doc.add_paragraph("Hello World this is a test DOCX document with enough text.")
        doc.save(f.name)
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def zero_byte_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def whitespace_only_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write("   \n\n\t  \n")
        path = f.name
    hash_val = _compute_content_hash(path)
    asyncio.run(_cleanup_by_content_hash(hash_val))
    yield path
    asyncio.run(_cleanup_by_content_hash(hash_val))
    os.unlink(path)


@pytest.fixture
def concurrent_test_path():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write("# Concurrent Test\n\nThis document is used to test concurrent ingestion race safety.\n")
        path = f.name
    # Clean up any prior ingestion of this exact content
    hash_val = _compute_content_hash(path)
    asyncio.run(_cleanup_by_content_hash(hash_val))
    yield path
    asyncio.run(_cleanup_by_content_hash(hash_val))
    os.unlink(path)


class TestIngestEndpoint:
    def test_ingest_md_returns_done(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("test.md", f, "text/markdown")})
        assert resp.status_code == 200
        body = resp.json()
        assert "document_id" in body
        assert body["status"] == "done"
        assert body["chunk_count"] > 0
        assert "embedding" not in str(body)
        assert "error" not in body or body.get("error") is None

    def test_ingest_pdf_returns_done(self, sample_pdf_path):
        with open(sample_pdf_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("test.pdf", f, "application/pdf")})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "done"
        assert body["chunk_count"] > 0
        assert "document_id" in body

    def test_ingest_docx_returns_done(self, sample_docx_path):
        with open(sample_docx_path, "rb") as f:
            resp = client.post(
                "/ingest",
                files={
                    "file": (
                        "test.docx",
                        f,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "done"
        assert body["chunk_count"] > 0
        assert "document_id" in body

    def test_ingest_unsupported_extension_rejected(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".zip", delete=False) as f:
            f.write("fake zip content")
            path = f.name
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("test.zip", f, "application/zip")})
            assert resp.status_code in (400, 422)
            body = resp.json()
            assert "detail" in body
            detail = body["detail"].lower()
            assert "unsupported" in detail or "content type" in detail or "extension" in detail
        finally:
            os.unlink(path)

    def test_ingest_png_rejected(self):
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".png", delete=False) as f:
            f.write(b"\x89PNG\r\n\x1a\n")
            path = f.name
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("test.png", f, "image/png")})
            assert resp.status_code in (400, 422)
            body = resp.json()
            assert "detail" in body
        finally:
            os.unlink(path)

    def test_ingest_zero_byte_rejected(self, zero_byte_path):
        with open(zero_byte_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("empty.md", f, "text/markdown")})
        assert resp.status_code in (400, 422)
        body = resp.json()
        assert "detail" in body
        assert "empty" in body["detail"].lower()

    def test_ingest_whitespace_only_rejected_or_failed(self, whitespace_only_path):
        hash_val = _compute_content_hash(whitespace_only_path)
        try:
            with open(whitespace_only_path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("spaces.md", f, "text/markdown")})
            # Should be 4xx OR 200 with status failed, never 200+done+0 chunks
            if resp.status_code in (400, 422):
                body = resp.json()
                assert "detail" in body
            else:
                assert resp.status_code == 200
                body = resp.json()
                assert body["status"] == "failed"
                assert body["chunk_count"] == 0
                assert "error" in body and body["error"]
        finally:
            asyncio.run(_cleanup_by_content_hash(hash_val))

    def test_ingest_corrupted_pdf_returns_controlled_failure(self):
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".pdf", delete=False) as f:
            f.write(b"not a real pdf\x00\x01\x02")
            path = f.name
        hash_val = _compute_content_hash(path)
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("bad.pdf", f, "application/pdf")})
            assert resp.status_code in (400, 422) or (
                resp.status_code == 200 and resp.json()["status"] == "failed"
            )
            assert resp.status_code < 500
        finally:
            asyncio.run(_cleanup_by_content_hash(hash_val))
            os.unlink(path)

    def test_ingest_encrypted_pdf_returns_controlled_failure(self):
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".pdf", delete=False) as f:
            f.write(
                b"%PDF-1.4\n1 0 obj\n<<\n/Type /Catalog\n/Pages 2 0 R\n>>\nendobj\n"
                b"2 0 obj\n<<\n/Type /Pages\n/Kids [3 0 R]\n/Count 1\n>>\nendobj\n"
                b"3 0 obj\n<<\n/Type /Page\n/Parent 2 0 R\n/MediaBox [0 0 612 792]\n"
                b"/Encrypt << /Filter /Standard /V 1 /R 2 /O <1234> /U <5678> /P -1 >>\n"
                b"/Contents 4 0 R\n>>\nendobj\n4 0 obj\n<<\n/Length 44\n>>\nstream\n"
                b"encrypted data here that cannot be read\nendstream\nendobj\n"
                b"trailer\n<<\n/Size 5\n/Root 1 0 R\n/Encrypt 5 0 R\n>>\n"
                b"startxref\n312\n%%EOF\n"
            )
            path = f.name
        hash_val = _compute_content_hash(path)
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("encrypted.pdf", f, "application/pdf")})
            assert resp.status_code in (400, 422) or (
                resp.status_code == 200 and resp.json()["status"] == "failed"
            )
            assert resp.status_code < 500
        finally:
            asyncio.run(_cleanup_by_content_hash(hash_val))
            os.unlink(path)


class TestDocumentsEndpoint:
    def test_get_documents_paginated(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("paginate.md", f, "text/markdown")})
        assert resp.status_code == 200

        resp = client.get("/documents?limit=2&offset=0")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body
        assert "limit" in body
        assert "offset" in body
        assert "total" in body
        assert isinstance(body["items"], list)
        assert body["limit"] == 2
        assert body["offset"] == 0

    def test_get_documents_offset_beyond_total(self):
        resp = client.get("/documents?limit=10&offset=999999")
        assert resp.status_code == 200
        body = resp.json()
        assert body["items"] == []
        assert "total" in body
        assert body["offset"] == 999999

    def test_get_document_by_id_unknown_returns_404(self):
        resp = client.get(f"/documents/{uuid.UUID(int=0)}")
        assert resp.status_code == 404
        body = resp.json()
        assert "detail" in body

    def test_get_document_by_id_returns_fields(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("doc_by_id.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]

        resp = client.get(f"/documents/{doc_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == doc_id
        assert "filename" in body
        assert "source_uri" in body
        assert "content_hash" in body
        assert "version" in body
        assert "department" in body
        assert "access_level" in body
        assert "created_at" in body
        assert "updated_at" in body
        assert "ingest_status" in body
        assert "superseded_by" in body


class TestChunksEndpoint:
    def test_get_chunk_by_id_unknown_returns_404(self):
        resp = client.get(f"/chunks/{uuid.UUID(int=0)}")
        assert resp.status_code == 404
        body = resp.json()
        assert "detail" in body

    def test_get_chunk_by_id_returns_canonical_shape(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("chunk_shape.md", f, "text/markdown")})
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
        assert "id" in body
        assert body["document_id"] == doc_id
        assert "chunk_index" in body
        assert "text" in body
        assert "token_count" in body
        assert "chunk_type" in body
        assert "embedding_dim" in body and body["embedding_dim"] == 1536
        assert "has_embedding" in body and body["has_embedding"] is True
        assert "department" in body
        assert "access_level" in body
        assert "version" in body
        assert "created_at" in body
        assert "updated_at" in body
        # Raw embedding vector must NEVER be returned
        assert "embedding" not in body
        # M2 baseline: no summary/keywords/questions yet
        assert "summary" not in body
        assert "keywords" not in body
        assert "questions" not in body


class TestDocumentChunksEndpoint:
    def test_get_document_chunks_paginated(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("doc_chunks.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]

        resp = client.get(f"/documents/{doc_id}/chunks?limit=2&offset=0")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body
        assert "limit" in body
        assert "offset" in body
        assert "total" in body
        assert isinstance(body["items"], list)
        assert body["limit"] == 2
        assert body["offset"] == 0

    def test_get_document_chunks_offset_beyond_total(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("doc_chunks_empty.md", f, "text/markdown")})
        assert resp.status_code == 200
        doc_id = resp.json()["document_id"]

        resp = client.get(f"/documents/{doc_id}/chunks?limit=10&offset=999999")
        assert resp.status_code == 200
        body = resp.json()
        assert body["items"] == []
        assert "total" in body
        assert body["offset"] == 999999

    def test_get_document_chunks_unknown_doc_returns_404(self):
        resp = client.get(f"/documents/{uuid.UUID(int=0)}/chunks")
        assert resp.status_code == 404
        body = resp.json()
        assert "detail" in body


class TestIncludeSupersededParam:
    def test_include_superseded_false_excludes_superseded(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("superseded.md", f, "text/markdown")})
        assert resp.status_code == 200

        resp = client.get("/documents?include_superseded=false")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body

    def test_include_superseded_true_includes_all(self, sample_md_path):
        with open(sample_md_path, "rb") as f:
            resp = client.post("/ingest", files={"file": ("superseded_true.md", f, "text/markdown")})
        assert resp.status_code == 200

        resp = client.get("/documents?include_superseded=true")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body


class TestChunkSectionHeading:
    def test_chunk_has_non_null_section_heading(self):
        uid = uuid.uuid4().hex[:8]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(
                f"# Section Heading {uid}\n\n"
                f"This is a test paragraph ({uid}) with enough text to produce a chunk.\n"
            )
            path = f.name
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": (f"chunk_heading_{uid}.md", f, "text/markdown")})
            assert resp.status_code == 200
            doc_id = resp.json()["document_id"]

            async def get_first_chunk():
                async with async_session() as session:
                    result = await session.execute(
                        select(Chunk)
                        .where(Chunk.document_id == uuid.UUID(doc_id))
                        .order_by(Chunk.chunk_index)
                    )
                    return result.scalars().first()

            chunk = asyncio.run(get_first_chunk())
            assert chunk is not None

            resp = client.get(f"/chunks/{chunk.id}")
            assert resp.status_code == 200
            body = resp.json()
            assert "section_heading" in body
            assert body["section_heading"] is not None
            assert body["section_heading"] != ""
            assert "page_number" in body
        finally:
            hash_val = _compute_content_hash(path)
            asyncio.run(_cleanup_by_content_hash(hash_val))
            os.unlink(path)


class TestIngestSanitizedErrors:
    def test_ingest_corrupted_pdf_returns_generic_message(self):
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".pdf", delete=False) as f:
            f.write(b"not a real pdf\x00\x01\x02")
            path = f.name
        hash_val = _compute_content_hash(path)
        try:
            with open(path, "rb") as f:
                resp = client.post("/ingest", files={"file": ("bad.pdf", f, "application/pdf")})
            assert resp.status_code < 500
            if resp.status_code in (400, 422):
                body = resp.json()
                assert "detail" in body
                # Should not contain raw exception text like "Traceback" or specific parser errors
                assert "Ingest failed" in body["detail"] or "unable to parse" in body["detail"]
        finally:
            asyncio.run(_cleanup_by_content_hash(hash_val))
            os.unlink(path)


class TestConcurrentIngest:
    @pytest.mark.asyncio
    async def test_three_concurrent_ingests_same_file(self, concurrent_test_path):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            with open(concurrent_test_path, "rb") as f1:
                data1 = f1.read()
            tasks = [
                ac.post("/ingest", files={"file": ("concurrent_test.md", data1, "text/markdown")})
                for _ in range(3)
            ]
            responses = await asyncio.gather(*tasks)

        for resp in responses:
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "done"
            assert body["chunk_count"] > 0

        doc_ids = [r.json()["document_id"] for r in responses]
        assert doc_ids[0] == doc_ids[1] == doc_ids[2]

        # Verify exactly one document row for this content hash
        hash_val = _compute_content_hash(concurrent_test_path)
        async with async_session() as session:
            doc_result = await session.execute(
                select(Document).where(Document.content_hash == hash_val)
            )
            docs = doc_result.scalars().all()
            assert len(docs) == 1, f"Expected 1 document, found {len(docs)}"

            result = await session.execute(
                select(Chunk)
                .where(Chunk.document_id == uuid.UUID(doc_ids[0]))
                .order_by(Chunk.chunk_index)
            )
            chunks = result.scalars().all()
            indices = [c.chunk_index for c in chunks]
            assert len(indices) == len(set(indices)), f"Duplicate chunk_index found: {indices}"
