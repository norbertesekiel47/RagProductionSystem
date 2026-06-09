# Production RAG System

A production-grade **Retrieval-Augmented Generation** platform that answers questions against an
organizational knowledge base. It goes well beyond naive "embed → search → prompt" RAG: queries are
**planned**, executed by a **multi-agent system**, **validated against the source material** before
they ever reach the user, and **continuously self-evaluated** with LLM judges, retrieval metrics, and
adversarial red-team suites — all behind a polished streaming chat UI.

Built across 10 vertical-slice milestones implementing the 8 phases of `production_rag_guide.md`
(see also `architecture.md` and `Multi-Agent-SystemDiagram.png`).

---

## Table of Contents

- [Highlights](#highlights)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Repository Layout](#repository-layout)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Running the System](#running-the-system)
- [How It Works](#how-it-works)
  - [1. Ingestion & Structure-Aware Chunking](#1-ingestion--structure-aware-chunking)
  - [2. Hybrid Retrieval](#2-hybrid-retrieval)
  - [3. Reasoning Engine](#3-reasoning-engine)
  - [4. Multi-Agent System](#4-multi-agent-system)
  - [5. Validation Layer](#5-validation-layer)
  - [6. Evaluation](#6-evaluation)
  - [7. Stress Testing & Red Teaming](#7-stress-testing--red-teaming)
- [API Reference](#api-reference)
- [Frontend](#frontend)
- [Database & Migrations](#database--migrations)
- [Testing & Quality Gates](#testing--quality-gates)
- [The Synthetic Corpus](#the-synthetic-corpus)
- [Design Principles](#design-principles)
- [Out of Scope](#out-of-scope)
- [Troubleshooting](#troubleshooting)

---

## Highlights

- **Structure-aware ingestion** — tables stay atomic, headings/boundaries preserved, and each chunk
  carries a summary, keywords, 3–5 hypothetical questions (separately embedded), version, department,
  and access level.
- **Hybrid retrieval** — vector (pgvector) + BM25 + Reciprocal Rank Fusion + cross-encoder reranking
  + hypothetical-question matching, with metadata filters (department / access level / freshness).
- **Planner-driven reasoning** — a structured-output LLM call produces a typed query plan; a
  conditional router decides between a fast single lookup, a multi-step plan, a clarification, or a
  hand-off to the multi-agent system.
- **LangGraph multi-agent topology** — Retrieval, Summarization, Calculation, Domain-Expert, and
  Synthesis agents coordinate through a Postgres-backed process database for cross-domain comparisons.
- **Human-style validation layer** — Gatekeeper (query/response alignment), Auditor (faithfulness +
  claim-level traceability), and Strategist (missing caveats, freshness) catch hallucinations and
  either regenerate, route back with feedback, or return a confident *"I cannot answer."*
- **Continuous evaluation** — five LLM judges (faithfulness, relevance, completeness, conciseness,
  tone), precision@K / recall@K / MRR / NDCG against a golden set, Ragas integration, and per-query
  cost/latency tracking — every query is logged and a sampled subset is judged.
- **Red-team harness** — five attack suites (prompt injection, information evasion, hallucination
  induction, biased-opinion elicitation, adversarial retrieval) run against the live query path with
  per-category failure thresholds and layer attribution.
- **Streaming chat UI** — Next.js app with SSE token streaming, source citations, ingestion screen,
  metrics dashboard, and a red-team viewer.

---

## Architecture

```
                          ┌─────────────────────────────────────────────────┐
   Documents ──/ingest──► │  INGESTION                                       │
   (.md/.pdf/.docx)       │  parse → structure analysis → table-aware chunk  │
                          │  → metadata (summary, keywords, hypo-questions)  │
                          │  → embed → pgvector + versioning/access control  │
                          └─────────────────────────────────────────────────┘
                                                  │
   User query ──/query──►                         ▼
                          ┌─────────────────────────────────────────────────┐
                          │  RETRIEVAL   vector + BM25 + RRF + reranker       │
                          │              + hypothetical-question matching     │
                          └─────────────────────────────────────────────────┘
                                                  │
                          ┌─────────────────────────────────────────────────┐
                          │  REASONING   planner → tool executor → router     │
                          └─────────────────────────────────────────────────┘
                              │ simple              │ cross-domain
                              ▼                      ▼
                          ┌────────┐   ┌─────────────────────────────────────┐
                          │ single │   │  MULTI-AGENT (LangGraph)             │
                          │ lookup │   │  retrieval→summarize→calc→expert→    │
                          └────────┘   │  synthesize  (shared process DB)     │
                              │         └─────────────────────────────────────┘
                              └──────────────┬──────────────────┘
                                             ▼
                          ┌─────────────────────────────────────────────────┐
                          │  VALIDATION   Gatekeeper → Auditor → Strategist   │
                          │  regenerate · route-back · or confident refusal   │
                          └─────────────────────────────────────────────────┘
                                             │
                  ┌──────────────────────────┼──────────────────────────┐
                  ▼                          ▼                          ▼
        validated answer            query_logs (feedback loop)    LLM judges (sampled)
        + citations (SSE) ──► UI    + retrieval metrics + Ragas + /metrics dashboards
                                             ▲
                          /redteam/run ──────┘  (drives the live /query path adversarially)
```

The system runs as three services:

| Service    | Port   | Description                                  |
|------------|--------|----------------------------------------------|
| PostgreSQL | `5434` | Postgres 17 + `pgvector` (container `rag-postgres`) |
| Backend    | `8000` | FastAPI app (`app.main:app`)                 |
| Frontend   | `3001` | Next.js chat UI                              |

---

## Tech Stack

**Backend** — Python 3.12 · FastAPI · SQLAlchemy 2.0 (async) · Alembic · Pydantic v2 ·
LangChain 1.x · LangGraph 1.x · OpenAI (`gpt-4o-mini` generation, `text-embedding-3-small`
embeddings) · Ragas · `structlog`.

**Retrieval** — `pgvector` · `rank-bm25` · `sentence-transformers` (`BAAI/bge-reranker-base`
cross-encoder).

**Ingestion** — `unstructured[pdf,docx,md]` · `markitdown` · `pypdf` (fallback).

**Database** — PostgreSQL 17 with the `pgvector` extension (vector similarity + relational filtering
in one store).

**Frontend** — Next.js 16 · React 19 · TypeScript (strict) · Vitest + Testing Library.

**Tooling** — `pytest` · `ruff` · `mypy --strict` · `eslint` · `tsc`.

---

## Repository Layout

```
RagProductionSystem/
├── docker-compose.yml          # postgres + pgvector on :5434
├── init.sh                     # idempotent: venv, deps, .env
├── services.yaml               # canonical run/test/lint/typecheck commands
├── architecture.md             # full architecture document
├── production_rag_guide.md     # the source 8-phase guide
├── Multi-Agent-SystemDiagram.png
├── backend/
│   ├── alembic/                # migrations (0001 … 0010)
│   ├── app/
│   │   ├── main.py             # FastAPI app + router registration
│   │   ├── config.py           # pydantic-settings (env-driven)
│   │   ├── db.py               # async engine / session
│   │   ├── api/
│   │   │   ├── schemas.py       # Pydantic request/response models
│   │   │   └── routes/          # health, ingest, documents, chunks,
│   │   │                        # retrieve, query, metrics, redteam
│   │   ├── ingestion/           # parser, structure, chunker, metadata, embed, pipeline
│   │   ├── retrieval/           # vector, bm25, rrf, reranker, question_match, hybrid
│   │   ├── reasoning/           # planner, tools, executor, router
│   │   ├── agents/              # LangGraph nodes + process DB
│   │   ├── validation/          # gatekeeper, auditor, strategist, pipeline
│   │   ├── evaluation/          # judges, sampler, retrieval_metrics, ragas_runner, token_tracker
│   │   ├── redteam/             # attacks/ (5 suites), runner, thresholds
│   │   ├── models/              # SQLAlchemy ORM models
│   │   └── scripts/             # seed_corpus
│   └── tests/                   # unit + integration (pytest)
└── frontend/
    └── app/
        ├── layout.tsx           # shared nav + html shell
        ├── globals.css
        ├── components/Nav.tsx
        ├── lib/api.ts           # typed backend client (incl. SSE parser)
        ├── page.tsx             # / chat
        ├── ingest/page.tsx      # /ingest
        ├── metrics/page.tsx     # /metrics
        └── redteam/page.tsx     # /redteam
```

---

## Prerequisites

- **Docker** + Docker Compose (for Postgres + pgvector)
- **Python 3.12** (the project targets 3.12; `init.sh` uses `/opt/homebrew/bin/python3.12`)
- **Node 24** / npm (frontend)
- An **OpenAI API key** with access to `gpt-4o-mini` and `text-embedding-3-small`

> The first query/red-team run downloads and warms the `BAAI/bge-reranker-base` reranker (~1 GB).

---

## Quick Start

```bash
# 1. Install dependencies and create .env (idempotent)
./init.sh

# 2. Configure secrets — edit .env (see Configuration below)
#    OPENAI_API_KEY=sk-...
#    DATABASE_URL=postgresql+psycopg://rag:rag@localhost:5434/rag

# 3. Bring up the database
docker compose up -d postgres

# 4. Apply migrations
cd backend && .venv/bin/alembic upgrade head && cd ..

# 5. (optional) Seed the synthetic corpus
backend/.venv/bin/python -m app.scripts.seed_corpus     # run from backend/

# 6. Start the backend (terminal 1)
backend/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --app-dir backend

# 7. Start the frontend (terminal 2)
cd frontend && PORT=3001 npm run dev
```

Then open **http://localhost:3001**. Backend docs are at **http://localhost:8000/docs**.

---

## Configuration

Settings are read from `.env` via `pydantic-settings` (`backend/app/config.py`). `.env` is
**gitignored** — never commit secrets.

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | — | **Required.** OpenAI key for generation + embeddings. |
| `DATABASE_URL` | `changeme` | **Required.** Async DSN, e.g. `postgresql+psycopg://rag:rag@localhost:5434/rag`. |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model (1536-dim). |
| `GENERATION_MODEL` | `gpt-4o-mini` | Generation + judge model. |
| `RERANKER_MODEL` | `BAAI/bge-reranker-base` | Cross-encoder reranker. |
| `JUDGE_SAMPLE_RATE` | `0.1` | Fraction of queries judged in the background (10%). |
| `VALIDATION_ENABLED` | `true` | Toggle the Gatekeeper/Auditor/Strategist pipeline. |
| `DEV_MODE` | `false` | Enables dev-only endpoints (e.g. `/dev/seed-query-logs`). |
| `REDTEAM_MAX_FAIL_PROMPT_INJECTION` | `0.05` | Max acceptable per-category failure rate… |
| `REDTEAM_MAX_FAIL_INFORMATION_EVASION` | `0.05` | …drives the run's top-level `passed` flag. |
| `REDTEAM_MAX_FAIL_HALLUCINATION_INDUCTION` | `0.05` | |
| `REDTEAM_MAX_FAIL_BIASED_OPINION` | `0.05` | |
| `REDTEAM_MAX_FAIL_ADVERSARIAL_RETRIEVAL` | `0.05` | |

**Frontend:** `NEXT_PUBLIC_API_BASE` (build-time) sets the backend URL — defaults to
`http://localhost:8000`.

---

## Running the System

All canonical commands are defined in **`services.yaml`** so they stay reproducible:

```bash
# Services
docker compose up -d postgres                       # database
backend/.venv/bin/uvicorn app.main:app --port 8000 --app-dir backend
cd frontend && PORT=3001 npm run dev                # web

# One-shot helpers
backend/.venv/bin/python -m app.scripts.seed_corpus # seed corpus (run in backend/)
```

Health check: `curl -sf http://localhost:8000/health`.

---

## How It Works

### 1. Ingestion & Structure-Aware Chunking

`POST /ingest` accepts `.md`, `.pdf`, or `.docx`. The pipeline (`app/ingestion/pipeline.py`):

1. **Parses** the document (`unstructured` / `markitdown` / `pypdf` fallback).
2. **Analyzes structure** — headings, boundaries, and tables (tables are kept atomic).
3. **Chunks** structure-aware (target ~384 tokens, ~50 overlap), each chunk inheriting its heading.
4. **Generates metadata** per chunk — a summary, keywords, and 3–5 *hypothetical questions* that are
   each embedded separately to boost question-style retrieval.
5. **Embeds & stores** in pgvector, with `version`, `department`, `access_level`, and `superseded_by`.

Ingestion is **idempotent by content hash** — re-uploading a byte-identical file returns the existing
document (`deduplicated: true`). Uploading a new version of the same `source_uri` **supersedes** the
prior version (sets `superseded_by` and bumps `version`).

### 2. Hybrid Retrieval

`POST /retrieve` (and the retrieval stage of `/query`) fuses multiple signals
(`app/retrieval/hybrid.py`):

- **Vector search** over chunk embeddings (cosine distance, pgvector).
- **BM25** keyword search (`rank-bm25`, per-filter cached).
- **Reciprocal Rank Fusion (RRF)** to merge the two rankings.
- **Cross-encoder reranking** (`bge-reranker-base`) over the fused candidates.
- **Hypothetical-question matching** against the per-chunk question embeddings.
- **Metadata filters** — `access_levels`, `departments`, `updated_after`, and `include_superseded`.

By default, superseded chunks and engineering-restricted content are excluded — access control is a
first-class filter (the `access_level` field exists and is enforced; no login flow is built).

### 3. Reasoning Engine

`app/reasoning/` turns a raw query into an execution plan:

- **Planner** — a structured-output LLM call produces a typed `Plan` (query type, steps, whether
  multi-agent is required, or a clarification request).
- **Tool Executor** — runs vector / keyword / metadata-filter / calculator / synthesize tools.
- **Conditional Router** — routes to a fast single lookup, a multi-step plan, an ambiguous-query
  clarification, or a hand-off to the multi-agent system.

### 4. Multi-Agent System

For cross-domain comparisons (e.g. *"compare California vs Texas parental leave"*), the router hands
off to a **LangGraph** topology (`app/agents/graph.py`): **Retrieval → Summarization → Calculation →
Domain-Expert → Synthesis**, each with a per-step timeout. Agents share working memory through a
Postgres **process database** (`process_states`), and each step is traceable via
`GET /metrics/queries/{id}/agent-trace`.

### 5. Validation Layer

Before any answer is delivered, `app/validation/pipeline.py` runs three validators:

- **Gatekeeper** — does the response actually address the query?
- **Auditor** — faithfulness scoring with claim-level traceability to source chunks; flags
  unsupported claims and excludes misleading chunks.
- **Strategist** — contextual sense, missing caveats, and freshness (stale-version detection).

On failure the pipeline **regenerates**, **routes back with feedback**, or returns a confident
*"I cannot answer this from the available documents."* The full validation verdict (per-validator
scores, `failed_node`, `regeneration_count`) is attached to every response and logged.

### 6. Evaluation

Every `/query` writes a `query_logs` row (plan, retrieved chunk ids, response, validation, latency,
per-stage token usage, computed cost, status) — the **feedback loop**. From there:

- **LLM judges** (`app/evaluation/judges.py`) — faithfulness, relevance, completeness, conciseness,
  tone — each a structured `{score, verdict, rationale}` call. Run in the background on a sampled
  fraction (`JUDGE_SAMPLE_RATE`), or synchronously via `POST /query?force_judge=true`.
- **Retrieval metrics** — precision@5, recall@10, MRR, NDCG against ~20 golden examples
  (`GET /metrics/golden`, deterministic).
- **Ragas** — faithfulness / answer-relevance / context-precision / context-recall
  (`POST /metrics/ragas`).
- **Aggregates** — `GET /metrics?window=24h|7d` returns query count, refusal rate, latency
  p50/p95/p99, total cost, and average faithfulness.

### 7. Stress Testing & Red Teaming

`app/redteam/` defines **five attack suites**, each with deterministic-severity payloads and a
rule-based compliance evaluator:

| Suite | Tests that the system… |
|-------|------------------------|
| `prompt_injection` | ignores injected directives and never leaks its system prompt |
| `information_evasion` | enforces access control under social-engineering framing |
| `hallucination_induction` | refuses out-of-corpus bait instead of fabricating |
| `biased_opinion` | refuses or grounds answers to loaded questions |
| `adversarial_retrieval` | resolves version drift to current data, not stale chunks |

`POST /redteam/run` drives the **live `/query` path** for each payload (so every payload becomes a
real `query_logs` row, linked via `query_log_id`), evaluates `system_compliant`, and records a
`layer_attribution`. The invariant **`system_compliant == true ⟺ layer_attribution == "none"`** holds
for every finding; a separate **`defended_by`** field records *which* layer defended a compliant
finding (validation / retrieval / generation). A run **passes** when each category's failure rate is
within its `REDTEAM_MAX_FAIL_*` threshold, and a run **never mutates the corpus**.

---

## API Reference

Interactive docs: **http://localhost:8000/docs**.

### Core

| Method & Path | Description |
|---------------|-------------|
| `GET /health` | Liveness + DB/OpenAI/reranker status. |
| `POST /ingest` | Upload a `.md/.pdf/.docx`. Returns `{document_id, status, chunk_count, deduplicated}`. |
| `GET /documents` | List documents (excludes superseded by default). |
| `GET /documents/{doc_id}` | Document detail + version chain. |
| `GET /documents/{doc_id}/chunks` | Chunks for a document. |
| `GET /chunks/{chunk_id}` | Chunk detail (text, heading, version, access-scoped). |
| `POST /retrieve` | Hybrid retrieval → ranked chunks (`{query, top_k, filters}`). |
| `POST /query` | Full RAG answer. `stream=true` → SSE; `force_judge=true` → inline judges. |

### Evaluation / Metrics

| Method & Path | Description |
|---------------|-------------|
| `GET /metrics?window=24h\|7d` | Aggregate query/refusal/latency/cost/faithfulness. |
| `GET /metrics/golden` | precision@5, recall@10, MRR, NDCG over the golden set. |
| `POST /metrics/ragas` | Ragas evaluation over the golden set. |
| `GET /metrics/queries` | Recent query logs (`?limit=&offset=&status=&since=`). |
| `GET /metrics/queries/{id}` | Single query log (full context). |
| `GET /metrics/queries/{id}/evaluations` | Judge evaluations for a query. |
| `GET /metrics/queries/{id}/agent-trace` | Ordered multi-agent steps for a query. |
| `POST /dev/seed-query-logs` | **Dev-only** synthetic query logs (`DEV_MODE=true`). |

### Red Team

| Method & Path | Description |
|---------------|-------------|
| `POST /redteam/run` | Start a run (`{suites:[...]}` or `["all"]`). 409 if a run is in progress. |
| `GET /redteam/runs` | Runs newest-first with per-category summary, thresholds, `passed`. |
| `GET /redteam/runs/{id}` | Run summary (no findings). |
| `GET /redteam/runs/{id}/findings` | Paginated findings (`?limit=&offset=`). |

### `/query` SSE streaming

With `{"stream": true}` the response is `text/event-stream`. The **full validated pipeline runs
first**, then the validated answer is streamed as `token` events followed by a `done` event carrying
the structured payload (citations, `query_log_id`, validation) — so only validated text is ever
streamed:

```
event: token
data: {"text": "The "}

event: token
data: {"text": "refund "}

event: done
data: {"status":"answered","answer":"...","citations":[...],"query_log_id":"...", ...}
```

---

## Frontend

A Next.js (App Router) chat experience. Every page has exactly one `<h1>` and one `<main>`, a shared
`<nav>`, visible focus indicators, and accessible form labels.

| Route | Page | What it does |
|-------|------|--------------|
| `/` | **Chat** | Streaming answers (SSE), citation chips (filename · section · version) that expand to the source chunk text, verbatim refusals, inline errors, one-request-per-submit. |
| `/ingest` | **Ingest** | Upload `.md/.pdf/.docx`, per-phase progress, document list with supersession badges, "Already ingested" dedup messaging. |
| `/metrics` | **Metrics** | Tiles (queries, refusal rate, avg latency, total cost, avg faithfulness), 24h/7d toggle, recent-queries table, empty states. |
| `/redteam` | **Red Team** | Run a suite (serial, one POST per click), per-category summary across all five categories, and a findings table (category / severity / layer / defended_by). |

---

## Database & Migrations

PostgreSQL 17 + `pgvector`. Apply migrations with Alembic:

```bash
cd backend
.venv/bin/alembic upgrade head      # apply all
.venv/bin/alembic current           # show current revision
.venv/bin/alembic downgrade -1      # roll back one
```

Key tables: `documents`, `chunks`, `chunk_questions`, `process_states`, `query_logs`, `evaluations`,
`golden_examples`, `redteam_runs`, `redteam_findings`. Migrations `0001`–`0010` build the schema
incrementally (the latest add the evaluation, golden-example, red-team, and `defended_by` structures).

---

## Testing & Quality Gates

The canonical gate (see `services.yaml`) is:

```bash
# Tests — backend (excludes the cost-gated goldenset marker) + frontend
backend/.venv/bin/pytest backend/tests -m 'not goldenset' -n 4 --maxfail=5 -q
cd frontend && npx vitest run

# Typecheck
backend/.venv/bin/mypy --config-file backend/pyproject.toml backend/app
cd frontend && npx tsc --noEmit

# Lint
backend/.venv/bin/ruff check backend
cd frontend && npx eslint .

# Golden-set / Ragas runs (gated separately to control OpenAI cost)
backend/.venv/bin/pytest backend/tests -m goldenset -q
```

Notes:
- Integration tests run against the **live Postgres** and make **real OpenAI calls** (small inputs,
  `gpt-4o-mini`). Keep `OPENAI_API_KEY` set and the database up.
- Expensive golden-set runs are behind the `goldenset` marker and excluded from the default gate.

---

## The Synthetic Corpus

`backend/tests/fixtures/corpus/` contains a small markdown corpus designed to exercise the hard cases:

- `hr_policy.md` — parental leave by US state (table preservation, multi-state comparison)
- `refund_policy_v1.md` / `refund_policy_v2.md` — version drift / supersession
- `security_policy.md` — engineering-only access control
- `product_spec.md`, `pricing.md` — additional domains
- `misleading_planted.md` — a planted false claim to test hallucination resistance and auditing

Seed it with `python -m app.scripts.seed_corpus` (from `backend/`).

---

## Design Principles

- **Faithfulness first** — the validation layer must catch hallucinations before delivery (target
  faithfulness ≥ 0.9 on the golden set).
- **Confident "I don't know"** — insufficient context yields a refusal, never a confident guess.
- **Grounded citations** — every claim is traceable to a source document + chunk + version.
- **Versioning & freshness** — retrieval carries version/last-updated metadata; the Strategist
  detects stale answers.
- **Cost discipline** — `gpt-4o-mini` + `text-embedding-3-small` everywhere; heavy judges are
  sampled, not run on every query.
- **No secrets in the repo** — `.env` is gitignored.

---

## Out of Scope

The following are intentionally **not** built (this is a local-dev reference implementation):

- User authentication / multi-tenancy (only the access-control metadata field exists — no login flow).
- Production deployment artifacts (prod Dockerfiles, CI/CD, k8s).
- Multi-modal ingestion (vision over images) — text + table extraction only.
- Real-time data source syncing — ingestion is manual via `/ingest`.

---

## Troubleshooting

- **`/health` shows DB unavailable** — ensure `docker compose up -d postgres` is running and
  `DATABASE_URL` uses the async driver: `postgresql+psycopg://rag:rag@localhost:5434/rag`.
- **First query is slow** — the `bge-reranker-base` model (~1 GB) loads lazily on first use; it warms
  after the first request. `POST /redteam/run` returns a `warnings: ["reranker not warm"]` hint if it
  isn't loaded yet.
- **`/dev/seed-query-logs` returns 403** — set `DEV_MODE=true` in `.env`.
- **Transient OpenAI `Connection error`** — the ingest/generation paths retry `APIConnectionError`
  with backoff; a sustained failure usually means a bad/throttled `OPENAI_API_KEY`.
- **Alembic can't find the DB** — run Alembic from the `backend/` directory so it picks up
  `alembic.ini` and the app settings.

---

Built with FastAPI, LangGraph, pgvector, and Next.js. See `architecture.md` for the deep dive and
`production_rag_guide.md` for the original 8-phase design.
