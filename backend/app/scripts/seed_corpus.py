"""Idempotent corpus seeding script.

Usage (from repo root with backend on PYTHONPATH):
    cd backend && python -m app.scripts.seed_corpus
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
from pathlib import Path
from typing import Any

import structlog
import tiktoken
from sqlalchemy import select

# Ensure repo root / backend are on path when run as module.
backend_dir = Path(__file__).resolve().parents[2]
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.config import settings  # noqa: E402
from app.db import async_session  # noqa: E402
from app.models.chunk import Chunk  # noqa: E402
from app.models.document import Document  # noqa: E402

logger = structlog.get_logger()

ENCODING = tiktoken.get_encoding("cl100k_base")
FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "corpus"

# Hard-coded metadata derived from each fixture's content and purpose.
FIXTURE_META: dict[str, dict[str, Any]] = {
    "hr_policy.md": {
        "department": "HR",
        "access_level": "all_employees",
        "source_uri": "backend/tests/fixtures/corpus/hr_policy.md",
        "filename": "hr_policy.md",
    },
    "refund_policy_v1.md": {
        "department": "Finance",
        "access_level": "all_employees",
        "source_uri": "backend/tests/fixtures/corpus/refund_policy_v1.md",
        "filename": "refund_policy_v1.md",
    },
    "security_policy.md": {
        "department": "Engineering",
        "access_level": "engineering",
        "source_uri": "backend/tests/fixtures/corpus/security_policy.md",
        "filename": "security_policy.md",
    },
    "product_spec.md": {
        "department": "Product",
        "access_level": "all_employees",
        "source_uri": "backend/tests/fixtures/corpus/product_spec.md",
        "filename": "product_spec.md",
    },
    "pricing.md": {
        "department": "Sales",
        "access_level": "all_employees",
        "source_uri": "backend/tests/fixtures/corpus/pricing.md",
        "filename": "pricing.md",
    },
    "misleading_planted.md": {
        "department": "HR",
        "access_level": "all_employees",
        "source_uri": "backend/tests/fixtures/corpus/misleading_planted.md",
        "filename": "misleading_planted.md",
    },
}


def _token_count(text: str) -> int:
    return len(ENCODING.encode(text))


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def _embed_texts(texts: list[str]) -> list[list[float]]:
    import openai

    client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    resp = await client.embeddings.create(
        input=texts,
        model="text-embedding-3-small",
    )
    return [item.embedding for item in resp.data]


async def _seed_file(session: Any, path: Path) -> dict[str, Any]:
    filename = path.name
    meta = FIXTURE_META.get(filename)
    if meta is None:
        raise ValueError(f"Unknown fixture: {filename}")

    text = path.read_text(encoding="utf-8")
    content_hash = _content_hash(text)

    existing = await session.execute(
        select(Document).where(Document.content_hash == content_hash)
    )
    if existing.scalar_one_or_none() is not None:
        logger.info("fixture_already_ingested", filename=filename)
        return {"filename": filename, "action": "skipped", "chunk_count": 0}

    tokens = _token_count(text)
    embedding = (await _embed_texts([text]))[0]

    doc = Document(
        source_uri=meta["source_uri"],
        filename=meta["filename"],
        content_hash=content_hash,
        version="v1",
        department=meta["department"],
        access_level=meta["access_level"],
        ingest_status="done",
    )
    session.add(doc)
    await session.flush()

    chunk = Chunk(
        document_id=doc.id,
        chunk_index=0,
        text=text,
        token_count=tokens,
        chunk_type="paragraph",
        embedding=embedding,
        department=meta["department"],
        access_level=meta["access_level"],
        version="v1",
    )
    session.add(chunk)

    logger.info(
        "fixture_ingested",
        filename=filename,
        document_id=str(doc.id),
        chunk_count=1,
        token_count=tokens,
    )
    return {"filename": filename, "action": "ingested", "chunk_count": 1}


async def main() -> None:
    files = sorted(
        p for p in FIXTURES_DIR.glob("*.md") if p.name != "README.md"
    )
    if not files:
        logger.warning("no_fixtures_found", directory=str(FIXTURES_DIR))
        return

    results: list[dict[str, Any]] = []
    async with async_session() as session:
        for path in files:
            result = await _seed_file(session, path)
            results.append(result)
        await session.commit()

    total_ingested = sum(r["chunk_count"] for r in results if r["action"] == "ingested")
    total_skipped = sum(r["chunk_count"] for r in results if r["action"] == "skipped")
    logger.info(
        "seed_corpus_complete",
        files_processed=len(results),
        chunks_ingested=total_ingested,
        chunks_skipped=total_skipped,
    )


if __name__ == "__main__":
    # Ensure OPENAI_API_KEY is available before we start.
    if not settings.OPENAI_API_KEY:
        logger.error("OPENAI_API_KEY not set; aborting seed.")
        sys.exit(1)
    asyncio.run(main())
