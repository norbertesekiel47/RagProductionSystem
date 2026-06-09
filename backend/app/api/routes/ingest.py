from __future__ import annotations

import contextlib
import logging
import os
import tempfile
from pathlib import Path
from typing import Annotated, cast

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.api.schemas import IngestResponse
from app.ingestion.parser import ParseError
from app.ingestion.pipeline import Pipeline
from app.retrieval.bm25_search import invalidate_bm25_cache

logger = logging.getLogger(__name__)

router = APIRouter()

ALLOWED_EXTENSIONS = {
    ".md",
    ".markdown",
    ".pdf",
    ".docx",
    ".doc",
    ".txt",
    ".html",
    ".htm",
}


def _is_allowed(filename: str) -> bool:
    ext = Path(filename).suffix.lower()
    return ext in ALLOWED_EXTENSIONS


@router.post("/ingest", response_model=IngestResponse)
async def ingest(
    file: Annotated[UploadFile, File()],
    source_uri: Annotated[str | None, Form()] = None,
) -> IngestResponse:
    filename = file.filename or "unknown"

    if not _is_allowed(filename):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file extension '{Path(filename).suffix}'. "
                f"Supported: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            ),
        )

    # Read uploaded bytes to a temp file
    suffix = Path(filename).suffix
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    try:
        os.close(fd)
        contents = await file.read()
        if len(contents) == 0:
            raise HTTPException(status_code=400, detail="File is empty")
        with open(tmp_path, "wb") as f:
            f.write(contents)

        actual_source_uri = source_uri or filename
        pipeline = Pipeline()
        result = await pipeline.run(
            tmp_path,
            filename=filename,
            source_uri=actual_source_uri,
        )

        # Invalidate BM25 cache on any ingest (successful or not, corpus changed)
        invalidate_bm25_cache()

        return IngestResponse(
            document_id=cast(str, result["document_id"]),
            status=cast(str, result["status"]),
            chunk_count=cast(int, result["chunk_count"]),
            error=cast(str | None, result.get("error")),
            deduplicated=cast(bool, result.get("deduplicated", False)),
        )
    except ParseError as exc:
        logger.warning("Parse error during ingest: %s", exc)
        raise HTTPException(
            status_code=400, detail="Ingest failed: unable to parse the uploaded file"
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unexpected error during ingest")
        raise HTTPException(
            status_code=422, detail="Ingest failed: an unexpected error occurred"
        ) from exc
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
