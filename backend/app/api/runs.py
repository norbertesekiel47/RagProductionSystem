"""Traces: what a run searched for, what it read, what it cost."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.deps import ServicesDep, UserDep
from app.retrieval.search import load
from app.runs.store import list_runs, read_run

router = APIRouter()


@router.get("/runs")
async def runs(services: ServicesDep, user: UserDep) -> dict[str, Any]:
    async with services.database.reading_as(user) as connection:
        return {"runs": await list_runs(connection)}


@router.get("/runs/{run_id}")
async def run(run_id: uuid.UUID, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    async with services.database.reading_as(user) as connection:
        found = await read_run(connection, run_id)
        if found is None:
            # The same reply for a run that never existed and for someone else's.
            raise HTTPException(404, "There is no such run among yours.")
        passages = await load(connection, found["chunk_ids"])
    found["passages"] = {
        key: {
            "chunk_id": hit.chunk_id,
            "document_id": hit.document_id,
            "title": hit.title,
            "heading": hit.heading,
            "body": hit.body,
            "kind": hit.kind,
            "effective_from": hit.effective_from,
            "current": hit.effective_to is None,
        }
        for key, hit in passages.items()
    }
    return found
