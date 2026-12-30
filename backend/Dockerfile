# Build from the repository root, because the image carries the handbook pages and the evaluation results:
#   docker build -f backend/Dockerfile -t handbook-backend .
# One image runs the API, the worker, the setup command and the MCP server. Only the command differs.

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.15 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv/backend
# Dependencies come first, so a change to the code does not install them again.
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.12-slim
RUN useradd --system --no-create-home --uid 10001 app
# The app finds the pages at ../corpus and the results at ../evals, as it does in the repository.
WORKDIR /srv/backend
COPY --from=build /srv/backend/.venv .venv
COPY corpus /srv/corpus
COPY evals /srv/evals
COPY backend/alembic.ini ./
COPY backend/migrations migrations
COPY backend/app app
ENV PATH=/srv/backend/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
