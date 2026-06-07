from __future__ import annotations

import logging

from fastapi import APIRouter
from sqlalchemy import text

from app.db import async_session
from app.retrieval.reranker import warm_reranker

router = APIRouter()
logger = logging.getLogger(__name__)


async def _check_db() -> bool:
    try:
        async with async_session() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("DB health check failed", exc_info=True)
        return False


async def _check_openai() -> bool:
    import httpx

    from app.config import settings

    if not settings.OPENAI_API_KEY:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
            )
            return resp.status_code == 200
    except Exception:
        logger.warning("OpenAI health check failed", exc_info=True)
        return False


@router.get("/health")
async def health() -> dict[str, object]:
    db_ok = await _check_db()
    openai_ok = await _check_openai()
    # Trigger lazy reranker warm-up; never 5xx on failure
    try:
        reranker_ok = warm_reranker()
    except Exception:
        logger.warning("Reranker warm-up failed", exc_info=True)
        reranker_ok = False
    all_ok = db_ok and openai_ok and reranker_ok
    status = "ok" if all_ok else "degraded"
    payload: dict[str, object] = {
        "status": status,
        "db": db_ok,
        "openai": openai_ok,
        "reranker": reranker_ok,
    }
    return payload
