from __future__ import annotations

import os
import tempfile
import uuid

import pytest
from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document
from sqlalchemy import select


def _unique_suffix() -> str:
    """Return a short unique suffix to prevent content_hash collisions across parallel tests."""
    return uuid.uuid4().hex[:8]


class TestPipeline:
    @pytest.fixture
    def sample_md_path(self):
        uid = _unique_suffix()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(
                f"# Test Document {uid}\n\n"
                f"This is a test paragraph ({uid}).\n\n"
                f"Another paragraph here ({uid}).\n"
            )
            path = f.name
        yield path
        os.unlink(path)

    @pytest.fixture
    def small_md_path(self):
        uid = _unique_suffix()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write(f"A single short paragraph ({uid}).\n")
            path = f.name
        yield path
        os.unlink(path)

    @pytest.fixture
    def large_md_path(self):
        uid = _unique_suffix()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            sentences = [
                f"This is sentence number {i} in a long document for testing ({uid}).\n"
                for i in range(300)
            ]
            f.write(f"# Large Doc {uid}\n\n")
            f.write("".join(sentences))
            path = f.name
        yield path
        os.unlink(path)

    @pytest.mark.asyncio
    async def test_pipeline_creates_document_and_chunks(self, sample_md_path):
        from app.ingestion.pipeline import Pipeline

        pipeline = Pipeline()
        result = await pipeline.run(sample_md_path)

        assert result["status"] == "done"
        assert result["chunk_count"] > 0
        assert "document_id" in result

        # Verify in DB
        doc_id = uuid.UUID(result["document_id"])
        async with async_session() as session:
            doc_result = await session.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_result.scalar_one_or_none()
            assert doc is not None
            assert doc.filename.endswith(".md")
            assert doc.ingest_status == "done"

            chunk_result = await session.execute(
                select(Chunk).where(Chunk.document_id == doc_id).order_by(Chunk.chunk_index)
            )
            chunks = chunk_result.scalars().all()
            assert len(chunks) == result["chunk_count"]
            for i, chunk in enumerate(chunks):
                assert chunk.chunk_index == i
                assert chunk.token_count > 0
                assert chunk.embedding is not None
                assert len(chunk.embedding) == 1536

            # Clean up
            for chunk in chunks:
                await session.delete(chunk)
            await session.delete(doc)
            await session.commit()

    @pytest.mark.asyncio
    async def test_pipeline_idempotent(self, sample_md_path):
        from app.ingestion.pipeline import Pipeline

        pipeline = Pipeline()
        result1 = await pipeline.run(sample_md_path)
        result2 = await pipeline.run(sample_md_path)

        assert result1["document_id"] == result2["document_id"]
        assert result1["chunk_count"] == result2["chunk_count"]

        doc_id = uuid.UUID(result1["document_id"])
        async with async_session() as session:
            chunk_result = await session.execute(
                select(Chunk).where(Chunk.document_id == doc_id).order_by(Chunk.chunk_index)
            )
            chunks = chunk_result.scalars().all()
            assert len(chunks) == result1["chunk_count"]

            # Clean up
            for chunk in chunks:
                await session.delete(chunk)
            doc_result = await session.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_result.scalar_one()
            await session.delete(doc)
            await session.commit()

    @pytest.mark.asyncio
    async def test_pipeline_small_doc_one_chunk(self, small_md_path):
        from app.ingestion.pipeline import Pipeline

        pipeline = Pipeline()
        result = await pipeline.run(small_md_path)

        assert result["status"] == "done"
        assert result["chunk_count"] == 1

        doc_id = uuid.UUID(result["document_id"])
        async with async_session() as session:
            chunk_result = await session.execute(
                select(Chunk).where(Chunk.document_id == doc_id)
            )
            chunk = chunk_result.scalar_one()
            assert chunk.chunk_index == 0
            assert chunk.embedding is not None
            assert len(chunk.embedding) == 1536

            await session.delete(chunk)
            doc_result = await session.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_result.scalar_one()
            await session.delete(doc)
            await session.commit()

    @pytest.mark.asyncio
    async def test_pipeline_large_doc_contiguous_indices(self, large_md_path):
        from app.ingestion.pipeline import Pipeline

        pipeline = Pipeline()
        result = await pipeline.run(large_md_path)

        assert result["status"] == "done"
        assert result["chunk_count"] > 1

        doc_id = uuid.UUID(result["document_id"])
        async with async_session() as session:
            chunk_result = await session.execute(
                select(Chunk).where(Chunk.document_id == doc_id).order_by(Chunk.chunk_index)
            )
            chunks = chunk_result.scalars().all()
            indices = [c.chunk_index for c in chunks]
            assert indices == list(range(len(chunks)))

            # Check total token count is reasonable
            total_tokens = sum(c.token_count for c in chunks)
            assert total_tokens > 0

            for chunk in chunks:
                assert chunk.token_count <= 600 or chunk.chunk_type == "table"
                assert chunk.embedding is not None
                assert len(chunk.embedding) == 1536

            for chunk in chunks:
                await session.delete(chunk)
            doc_result = await session.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_result.scalar_one()
            await session.delete(doc)
            await session.commit()
