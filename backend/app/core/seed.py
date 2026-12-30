"""Load the bundled handbook pages. With the committed embeddings this needs no API key."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from typing import Any

import psycopg

from app.core.db import make_pool, one
from app.core.settings import ROOT, settings
from app.ingest.store import NewDocument, embedding_text, prepare, save
from app.llm.vectors import Embedder

CORPUS = ROOT / "corpus"


def bundled_documents() -> list[NewDocument]:
    manifest: list[dict[str, Any]] = json.loads((CORPUS / "manifest.json").read_text())
    return [
        NewDocument(
            source=entry["source"].lower(),
            title=entry["title"],
            groups=(entry["group"],),
            effective_from=date.fromisoformat(entry["effective"]),
            body=(CORPUS / "pages" / entry["file"]).read_text(),
            url=entry["url"],
        )
        for entry in manifest
    ]


async def seed(embedder: Embedder) -> tuple[int, list[str]]:
    """Returns the number of passages, and the texts whose embeddings are needed."""
    pool = make_pool(settings.worker_database_url, size=6)
    await pool.open(wait=True, timeout=30)
    gate = asyncio.Semaphore(6)
    texts: list[str] = []

    async def load(document: NewDocument) -> int:
        async with gate:
            prepared = await prepare(document, embedder)
            texts.extend(embedding_text(passage) for passage in prepared.passages)
            async with pool.connection() as connection, connection.transaction():
                await save(connection, prepared)
            return len(prepared.passages)

    counts = await asyncio.gather(*(load(document) for document in bundled_documents()))
    await pool.close()
    # Fresh statistics, so the planner picks the indexes from the first query. Only the owner may do this.
    with psycopg.connect(settings.owner_database_url, autocommit=True) as owner:
        owner.execute("VACUUM ANALYZE documents, chunks, chunk_terms, chunk_questions")
    return sum(counts), texts


async def seeded() -> bool:
    pool = make_pool(settings.worker_database_url, size=1)
    await pool.open(wait=True, timeout=30)
    async with pool.connection() as connection:
        row = await one(connection, "SELECT count(*) AS n FROM documents")
    await pool.close()
    return bool(row and row["n"] >= len(bundled_documents()))
