"""Pages a person can open, and the admin's way to add or remove one."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import AdminDep, ServicesDep, UserDep
from app.core.db import one, rows
from app.core.settings import settings
from app.ingest import queue
from app.ingest.store import MAX_CHARS, DocumentError, NewDocument
from app.retrieval.search import in_force, versions

router = APIRouter()
NOT_THERE = "There is no such page among the ones you can open."
NO_KEY = "Adding a page needs an OpenAI API key, to turn its text into vectors. Set OPENAI_API_KEY and start again."


class NewPage(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    source: str = Field(max_length=150)
    groups: list[str] = Field(min_length=1, max_length=6)
    effective_from: date
    body: str = Field(min_length=1, max_length=MAX_CHARS)


@router.get("/documents")
async def list_documents(services: ServicesDep, user: UserDep) -> dict[str, Any]:
    async with services.database.reading_as(user) as connection:
        found = await rows(
            connection,
            """SELECT d.id, d.source, d.title, d.groups, d.effective_from, d.effective_to,
                      length(d.body) AS chars, count(c.id) AS passages
                 FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
                GROUP BY d.id ORDER BY d.title, d.effective_from DESC""",
        )
    return {"documents": [{**row, "current": in_force(row["effective_from"], row["effective_to"])} for row in found]}


@router.get("/documents/{document_id:path}")
async def read_document(document_id: str, services: ServicesDep, user: UserDep) -> dict[str, Any]:
    async with services.database.reading_as(user) as connection:
        page = await one(
            connection,
            """SELECT id, source, title, url, groups, effective_from, effective_to, body
                 FROM documents WHERE id = %s""",
            (document_id,),
        )
        if page is None:
            raise HTTPException(404, NOT_THERE)
        page["passages"] = await rows(
            connection,
            """SELECT id, heading, kind, start_char, end_char FROM chunks
                WHERE document_id = %s ORDER BY ordinal""",
            (document_id,),
        )
        page["versions"] = await versions(connection, page["source"])
        page["current"] = in_force(page["effective_from"], page["effective_to"])
    return page


@router.post("/documents", status_code=202)
async def add_document(body: NewPage, services: ServicesDep, user: AdminDep) -> dict[str, Any]:
    if settings.public_demo:
        raise HTTPException(403, "Adding pages is turned off in the public demo.")
    try:
        document = NewDocument(body.source, body.title, tuple(body.groups), body.effective_from, body.body)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from error
    if services.model is None:
        raise HTTPException(503, NO_KEY)  # the worker would only find out later, as a failed job
    async with services.database.reading_as(user) as connection:
        job_id = await queue.add(connection, document, user)
    return {"job_id": str(job_id), "document_id": document.id}


@router.delete("/documents/{document_id:path}", status_code=202)
async def remove_document(document_id: str, services: ServicesDep, user: AdminDep) -> dict[str, Any]:
    """Remove one version of a page. The worker does it, because the role behind these routes can't change a page."""
    if settings.public_demo:
        raise HTTPException(403, "Removing pages is turned off in the public demo.")
    async with services.database.reading_as(user) as connection:
        page = await one(connection, "SELECT title FROM documents WHERE id = %s", (document_id,))
        if page is None:
            raise HTTPException(404, NOT_THERE)
        job_id = await queue.add_removal(connection, document_id, page["title"], user)
    return {"job_id": str(job_id), "document_id": document_id}


@router.get("/jobs")
async def list_jobs(services: ServicesDep, user: AdminDep) -> dict[str, Any]:
    async with services.database.reading_as(user) as connection:
        found = await rows(
            connection,
            """SELECT id, label, payload ? 'remove' AS removal, status, stage, attempts, max_attempts, error, result,
                      created_at, finished_at
                 FROM jobs ORDER BY created_at DESC LIMIT 30""",
        )
    return {"jobs": found}
