import uuid as uuid_mod

import pytest
from app.db import async_session
from app.models.chunk import Chunk
from app.models.document import Document
from sqlalchemy import select


@pytest.mark.asyncio
async def test_document_chunk_relationship() -> None:
    unique_hash = uuid_mod.uuid4().hex
    async with async_session() as session:
        doc = Document(
            source_uri="test://fixture",
            filename="test.md",
            content_hash=unique_hash,
            department="Test",
            access_level="all_employees",
            ingest_status="done",
        )
        session.add(doc)
        await session.flush()

        chunk = Chunk(
            document_id=doc.id,
            chunk_index=0,
            text="hello world",
            token_count=2,
            department="Test",
            access_level="all_employees",
        )
        session.add(chunk)
        await session.commit()

        result = await session.execute(
            select(Document).where(Document.id == doc.id)
        )
        loaded_doc = result.scalar_one()
        assert len(loaded_doc.chunks) == 1
        assert loaded_doc.chunks[0].text == "hello world"

        result = await session.execute(
            select(Chunk).where(Chunk.id == chunk.id)
        )
        loaded_chunk = result.scalar_one()
        assert loaded_chunk.document.id == doc.id

        # Clean up test rows so they do not leak into other tests or seed data.
        await session.delete(chunk)
        await session.delete(doc)
        await session.commit()
