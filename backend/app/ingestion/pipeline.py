from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from sqlalchemy import select, text

from app.db import async_session
from app.ingestion.chunker.token_chunker import chunk_text
from app.ingestion.embed import embed_texts
from app.ingestion.parser import ParseError, parse_file
from app.models.chunk import Chunk
from app.models.document import Document

logger = logging.getLogger(__name__)


def _compute_content_hash(file_path: str) -> str:
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(8192), b""):
            sha.update(byte_block)
    return sha.hexdigest()


def _advisory_lock_key(content_hash: str) -> int:
    """Convert first 8 bytes of hex hash to a signed 64-bit integer for pg_advisory_xact_lock."""
    return int(content_hash[:16], 16) % (2**63)


class Pipeline:
    async def run(self, file_path: str) -> dict[str, object]:
        if not os.path.exists(file_path):
            raise FileNotFoundError(file_path)

        content_hash = _compute_content_hash(file_path)
        filename = Path(file_path).name
        source_uri = file_path

        async with async_session() as session, session.begin():
            # Advisory lock keyed on content_hash for concurrent safety
            lock_key = _advisory_lock_key(content_hash)
            await session.execute(
                text("SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))"),
                {"lock_key": lock_key},
            )

            # Check for existing document
            existing_result = await session.execute(
                select(Document).where(Document.content_hash == content_hash)
            )
            existing_doc = existing_result.scalar_one_or_none()
            if existing_doc is not None:
                # Count existing chunks
                chunk_count_result = await session.execute(
                    select(Chunk).where(Chunk.document_id == existing_doc.id)
                )
                chunk_count = len(chunk_count_result.scalars().all())
                status = existing_doc.ingest_status or "done"
                # Never claim "done" with zero chunks — that would hide a prior failure
                if chunk_count == 0 and status == "done":
                    status = "failed"
                error: str | None = None
                if existing_doc.metadata_json and isinstance(existing_doc.metadata_json, dict):
                    error = existing_doc.metadata_json.get("error")
                return {
                    "document_id": str(existing_doc.id),
                    "status": status,
                    "chunk_count": chunk_count,
                    "error": error,
                }

            # Parse
            try:
                parsed = parse_file(file_path)
            except ParseError as exc:
                # Insert failed document row
                doc = Document(
                    source_uri=source_uri,
                    filename=filename,
                    content_hash=content_hash,
                    ingest_status="failed",
                    version="v1",
                    access_level="all_employees",
                    metadata_json={"error": str(exc)},
                )
                session.add(doc)
                await session.flush()
                return {
                    "document_id": str(doc.id),
                    "status": "failed",
                    "chunk_count": 0,
                    "error": str(exc),
                }

            # Chunk
            text_chunks = chunk_text(parsed.text)

            if not text_chunks:
                doc = Document(
                    source_uri=source_uri,
                    filename=filename,
                    content_hash=content_hash,
                    ingest_status="failed",
                    version="v1",
                    access_level="all_employees",
                    metadata_json={"error": "No chunks produced"},
                )
                session.add(doc)
                await session.flush()
                return {
                    "document_id": str(doc.id),
                    "status": "failed",
                    "chunk_count": 0,
                    "error": "No chunks produced",
                }

            # Create document row
            doc = Document(
                source_uri=source_uri,
                filename=filename,
                content_hash=content_hash,
                ingest_status="embedding",
                version="v1",
                access_level="all_employees",
            )
            session.add(doc)
            await session.flush()

            # Embed chunk texts
            texts = [c.text for c in text_chunks]
            embeddings = await embed_texts(texts)

            # Persist chunks
            for i, tc in enumerate(text_chunks):
                emb = embeddings[i] if i < len(embeddings) else None
                chunk = Chunk(
                    document_id=doc.id,
                    chunk_index=tc.chunk_index,
                    text=tc.text,
                    token_count=tc.token_count,
                    chunk_type=tc.chunk_type,
                    embedding=emb,
                    access_level="all_employees",
                    version="v1",
                )
                session.add(chunk)

            doc.ingest_status = "done"
            return {
                "document_id": str(doc.id),
                "status": "done",
                "chunk_count": len(text_chunks),
            }
