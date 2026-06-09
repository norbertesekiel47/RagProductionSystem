from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from pathlib import Path

from sqlalchemy import select, text

from app.db import async_session
from app.ingestion.chunker.structure_chunker import chunk_tree
from app.ingestion.chunker.token_chunker import TextChunk
from app.ingestion.embed import embed_texts
from app.ingestion.metadata.keywords import extract_keywords
from app.ingestion.metadata.questions import generate_questions
from app.ingestion.metadata.summary import generate_summary
from app.ingestion.parser import ParseError, parse_file
from app.ingestion.structure import analyze
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.question import ChunkQuestion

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


def _source_uri_lock_key(source_uri: str) -> int:
    """Convert source_uri to a signed 64-bit integer for pg_advisory_xact_lock."""
    sha = hashlib.sha256(source_uri.encode("utf-8")).hexdigest()
    return int(sha[:16], 16) % (2**63)


class Pipeline:
    async def run(
        self,
        file_path: str,
        *,
        filename: str | None = None,
        source_uri: str | None = None,
        department: str | None = None,
        access_level: str | None = None,
        version: int | None = None,
    ) -> dict[str, object]:
        if not os.path.exists(file_path):
            raise FileNotFoundError(file_path)

        content_hash = _compute_content_hash(file_path)
        actual_filename = filename or Path(file_path).name
        actual_source_uri = source_uri or actual_filename
        fallback_heading = Path(actual_filename).stem

        async with async_session() as session, session.begin():
            # Advisory lock on source_uri to serialize version chains for the same source
            uri_lock_key = _source_uri_lock_key(actual_source_uri)
            await session.execute(
                text("SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))"),
                {"lock_key": uri_lock_key},
            )

            # Advisory lock keyed on content_hash for concurrent safety
            lock_key = _advisory_lock_key(content_hash)
            await session.execute(
                text("SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))"),
                {"lock_key": lock_key},
            )

            # Check for existing document by content_hash (idempotency)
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
                    "deduplicated": True,
                }

            # Parse
            try:
                parsed = parse_file(file_path)
            except ParseError:
                # Insert failed document row
                doc = Document(
                    source_uri=actual_source_uri,
                    filename=actual_filename,
                    content_hash=content_hash,
                    ingest_status="failed",
                    version=version or 1,
                    access_level=access_level or "all_employees",
                    department=department,
                    metadata_json={"error": "Parse error: unable to extract text from the uploaded file"},
                )
                session.add(doc)
                await session.flush()
                return {
                    "document_id": str(doc.id),
                    "status": "failed",
                    "chunk_count": 0,
                    "error": "Parse error: unable to extract text from the uploaded file",
                }

            # Extract metadata from frontmatter if not explicitly provided
            meta = parsed.metadata or {}
            actual_department = department or meta.get("department")
            actual_access_level = access_level or meta.get("access_level") or "all_employees"

            # Structure analysis + chunking
            tree = analyze(parsed)
            text_chunks = chunk_tree(tree, fallback_heading=fallback_heading)

            if not text_chunks:
                doc = Document(
                    source_uri=actual_source_uri,
                    filename=actual_filename,
                    content_hash=content_hash,
                    ingest_status="failed",
                    version=version or 1,
                    access_level=actual_access_level,
                    department=actual_department,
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

            # Determine version number for this source_uri
            # Find the latest existing version for this source_uri
            latest_result = await session.execute(
                select(Document)
                .where(Document.source_uri == actual_source_uri)
                .where(Document.superseded_by.is_(None))
                .order_by(Document.created_at.desc())
            )
            latest_doc = latest_result.scalars().first()
            actual_version = version or 1
            if latest_doc is not None:
                actual_version = latest_doc.version + 1
                # Mark the previous latest as superseded (will be done after flush)

            # Create document row
            doc = Document(
                source_uri=actual_source_uri,
                filename=actual_filename,
                content_hash=content_hash,
                ingest_status="embedding",
                version=actual_version,
                access_level=actual_access_level,
                department=actual_department,
            )
            session.add(doc)
            await session.flush()

            # Update previous latest version's superseded_by pointer
            if latest_doc is not None:
                latest_doc.superseded_by = doc.id

            # Embed chunk texts
            texts = [c.text for c in text_chunks]
            embeddings = await embed_texts(texts)

            # Persist chunks
            chunk_objs: list[tuple[Chunk, TextChunk]] = []
            for i, tc in enumerate(text_chunks):
                emb = embeddings[i] if i < len(embeddings) else None
                chunk = Chunk(
                    document_id=doc.id,
                    chunk_index=tc.chunk_index,
                    text=tc.text,
                    token_count=tc.token_count,
                    chunk_type=tc.chunk_type,
                    section_heading=tc.section_heading,
                    page_number=tc.page_number,
                    embedding=emb,
                    department=actual_department,
                    access_level=actual_access_level,
                    version=actual_version,
                )
                session.add(chunk)
                chunk_objs.append((chunk, tc))

            await session.flush()

            # Enrich metadata per chunk with bounded concurrency
            semaphore = asyncio.Semaphore(5)

            async def _enrich_one(chunk: Chunk, tc: TextChunk) -> tuple[Chunk, list[str]]:
                async with semaphore:
                    try:
                        chunk.summary = await generate_summary(tc.text)
                    except Exception as exc:
                        logger.warning("Summary failed for chunk %s: %s", chunk.id, exc)
                        chunk.summary = ""
                    try:
                        chunk.keywords = await extract_keywords(tc.text)
                    except Exception as exc:
                        logger.warning("Keywords failed for chunk %s: %s", chunk.id, exc)
                        chunk.keywords = []
                    try:
                        questions = await generate_questions(tc.text, tc.chunk_type)
                    except Exception as exc:
                        logger.warning("Questions failed for chunk %s: %s", chunk.id, exc)
                        questions = []
                    return chunk, questions

            enrich_tasks = [
                asyncio.create_task(_enrich_one(chunk, tc))
                for chunk, tc in chunk_objs
            ]
            enriched = await asyncio.gather(*enrich_tasks)

            # Collect all questions for batch embedding
            all_questions: list[tuple[Chunk, str]] = []
            for chunk, questions in enriched:
                for q in questions:
                    all_questions.append((chunk, q))

            if all_questions:
                question_texts = [q for _, q in all_questions]
                question_embeddings = await embed_texts(question_texts)
                for i, (chunk, q_text) in enumerate(all_questions):
                    emb = question_embeddings[i] if i < len(question_embeddings) else None
                    session.add(
                        ChunkQuestion(
                            chunk_id=chunk.id,
                            question=q_text,
                            embedding=emb,
                        )
                    )

            doc.ingest_status = "done"
            return {
                "document_id": str(doc.id),
                "status": "done",
                "chunk_count": len(text_chunks),
            }
