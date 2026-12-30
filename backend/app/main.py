"""The API."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import DataError
from starlette.exceptions import HTTPException

from app.api import ask, documents, results, runs, session
from app.core.db import one
from app.core.settings import settings
from app.core.telemetry import configure
from app.services import build

_DEFAULT_SECRET = "local-development-only-change-me-please"  # noqa: S105 - a placeholder this file rejects


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure()
    if settings.secure_cookies and settings.session_secret.get_secret_value() == _DEFAULT_SECRET:
        raise RuntimeError("set SESSION_SECRET before running with secure cookies")
    services = build()
    await services.database.open()
    app.state.services = services
    yield
    await services.database.close()


app = FastAPI(title="Handbook", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (session, ask, documents, runs, results):
    app.include_router(module.router, prefix="/api")


@app.middleware("http")
async def no_store(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """What someone may read depends on who they are, so no cache in between may keep it."""
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(HTTPException)
async def http_problem(request: Request, error: HTTPException) -> JSONResponse:
    return JSONResponse({"error": error.detail}, error.status_code, headers=error.headers)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
    first = error.errors()[0]
    field = ".".join(str(part) for part in first["loc"][1:])  # the first part is "body" or "path"
    return JSONResponse({"error": f"{field}: {first['msg']}" if field else first["msg"]}, 422)


@app.exception_handler(DataError)
async def unstorable(request: Request, error: DataError) -> JSONResponse:
    """Postgres cannot hold every string: a NUL character, for one."""
    return JSONResponse({"error": "The request has a character in it that cannot be stored or looked up."}, 422)


@app.get("/api/health")
async def health(request: Request) -> dict[str, Any]:
    services = request.app.state.services
    async with services.database.anonymous() as connection:
        await one(connection, "SELECT 1 AS ok")
    return {"ok": True, "live": services.model is not None}
