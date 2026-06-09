from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, OperationalError

from app.api.routes.chunks import router as chunks_router
from app.api.routes.documents import router as documents_router
from app.api.routes.health import router as health_router
from app.api.routes.ingest import router as ingest_router
from app.api.routes.metrics import router as metrics_router
from app.api.routes.query import router as query_router
from app.api.routes.redteam import router as redteam_router
from app.api.routes.retrieve import router as retrieve_router


def create_app() -> FastAPI:
    app = FastAPI()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3001"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["content-type"],
    )

    app.include_router(health_router)
    app.include_router(ingest_router)
    app.include_router(documents_router)
    app.include_router(chunks_router)
    app.include_router(retrieve_router)
    app.include_router(query_router)
    app.include_router(metrics_router)
    app.include_router(redteam_router)

    @app.exception_handler(404)
    async def _not_found(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    @app.exception_handler(OperationalError)
    @app.exception_handler(DBAPIError)
    async def _db_unavailable(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "Database unavailable"},
        )

    return app


app = create_app()
