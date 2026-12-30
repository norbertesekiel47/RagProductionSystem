"""Load the bundled handbook pages. With the committed embeddings this needs no API key."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date
from typing import Any

import psycopg

from app.core.db import make_pool
from app.core.settings import ROOT, settings
from app.ingest.store import NewDocument, embedding_text, prepare, save
from app.llm.vectors import Embedder

CORPUS = ROOT / "corpus"


MANIFEST = CORPUS / "manifest.json"


def bundled_documents() -> list[NewDocument]:
    manifest: list[dict[str, Any]] = json.loads(MANIFEST.read_text())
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
        owner.execute("VACUUM ANALYZE documents, chunks, chunk_terms")
        owner.execute("INSERT INTO loaded_corpora (sha256) VALUES (%s) ON CONFLICT DO NOTHING", (_manifest_hash(),))
    return sum(counts), texts


def seeded() -> bool:
    """True once these bundled pages were loaded to the end, whatever the admin has added or removed since."""
    with psycopg.connect(settings.owner_database_url) as owner:
        found = owner.execute("SELECT 1 FROM loaded_corpora WHERE sha256 = %s", (_manifest_hash(),)).fetchone()
    return found is not None


def _manifest_hash() -> str:
    """The manifest holds the hash of every page, so this changes when any page does."""
    return hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
