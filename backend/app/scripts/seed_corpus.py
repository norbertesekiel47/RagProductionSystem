"""Idempotent corpus seeding script.

Usage (from repo root with backend on PYTHONPATH):
    cd backend && python -m app.scripts.seed_corpus
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, cast

import structlog

# Ensure repo root / backend are on path when run as module.
backend_dir = Path(__file__).resolve().parents[2]
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.config import settings  # noqa: E402
from app.ingestion.pipeline import Pipeline  # noqa: E402

logger = structlog.get_logger()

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
    "refund_policy_v2.md": {
        "department": "Finance",
        "access_level": "all_employees",
        "source_uri": "backend/tests/fixtures/corpus/refund_policy_v1.md",
        "filename": "refund_policy_v2.md",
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


async def _seed_file(path: Path) -> dict[str, Any]:
    filename = path.name
    meta = FIXTURE_META.get(filename)
    if meta is None:
        raise ValueError(f"Unknown fixture: {filename}")

    pipeline = Pipeline()
    result = await pipeline.run(
        str(path),
        filename=meta["filename"],
        source_uri=meta["source_uri"],
        department=meta["department"],
        access_level=meta["access_level"],
        version=1,
    )

    chunk_count = cast(int, result["chunk_count"])
    action = "ingested" if result["status"] == "done" and chunk_count > 0 else "skipped"
    if action == "skipped":
        logger.info("fixture_already_ingested", filename=filename)
    else:
        logger.info(
            "fixture_ingested",
            filename=filename,
            document_id=str(result["document_id"]),
            chunk_count=result["chunk_count"],
        )

    return {
        "filename": filename,
        "action": action,
        "chunk_count": chunk_count,
        "document_id": result["document_id"],
    }


async def main() -> None:
    files = sorted(
        p for p in FIXTURES_DIR.glob("*.md") if p.name != "README.md"
    )
    if not files:
        logger.warning("no_fixtures_found", directory=str(FIXTURES_DIR))
        return

    results: list[dict[str, Any]] = []
    for path in files:
        result = await _seed_file(path)
        results.append(result)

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
