"""Ask a question and watch it being answered, as server-sent events."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints

from app.api.deps import ServicesDep, UserDep, caller
from app.core.limits import allow
from app.core.settings import settings
from app.runs import recorded
from app.runs.answer import Mode, answer

router = APIRouter()
log = structlog.get_logger()


class Ask(BaseModel):
    # Postgres can't store a NUL character.
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500, pattern=r"^[^\x00]*$")
    ]
    mode: Mode = "agent"


@router.post("/ask")
async def ask(body: Ask, request: Request, services: ServicesDep, user: UserDep) -> StreamingResponse:
    who = caller(request, user)
    if not await allow(services.database, who, settings.questions_per_minute, 60):
        raise _too_many(f"{settings.questions_per_minute} questions a minute is the limit.", 60)
    if not await allow(services.database, who, settings.questions_per_day, 86_400):
        raise _too_many(
            f"{settings.questions_per_day} questions a day is the limit. It is counted anew at 00:00 UTC.", 86_400
        )

    async def stream() -> AsyncIterator[str]:
        try:
            async for name, data in answer(services, user, body.question, body.mode):
                yield _event(name, data)
        except Exception:
            # The reason goes to the log. The caller learns only that it failed.
            log.exception("ask_failed")
            yield _event("error", {"message": "Something went wrong on our side. Please try again."})

    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)


@router.get("/suggested")
async def suggested(user: UserDep) -> dict[str, Any]:
    """Questions to start with, and one to ask as two people."""
    return {"questions": recorded.suggested(user.id), "contrast": recorded.contrast(user.id)}


def _too_many(message: str, window: int) -> HTTPException:
    """The windows of `allow` start at whole multiples of their length, so the end of this one is known."""
    return HTTPException(429, message, headers={"Retry-After": str(window - int(time.time()) % window)})


def _event(name: str, data: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
