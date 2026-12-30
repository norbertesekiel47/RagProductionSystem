.DEFAULT_GOAL := help
.PHONY: help setup dev dev-api dev-worker dev-web test lint gate ablation scale eval reproduce redteam up down

UV := uv run --frozen
# For `make eval`: the name of the results file, and which questions to answer.
NAME ?= local
SPLIT ?= dev
# The red team and the scale test each get a database of their own, made next to the real one.
SIDE_DATABASE = OWNER_DATABASE_URL=postgresql://rag:rag@localhost:$${POSTGRES_PORT:-5434}/handbook_$@
define make_side_database
	docker compose exec -T postgres createdb -U rag handbook_$@ || true
	cd backend && $(SIDE_DATABASE) $(UV) python -m app.cli setup
endef

help: ## Show this list
	@awk -F ':.*## ' '/^[a-z-]+:.*## / { printf "  make %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

setup: ## Install everything, start Postgres and load the handbook pages
	cd backend && uv sync --frozen
	cd frontend && npm ci
	docker compose up --detach --wait postgres
	cd backend && $(UV) python -m app.cli setup

dev: ## Run the API, the worker and the web app with live reload (run `make setup` once first)
	@$(MAKE) -j3 dev-api dev-worker dev-web

dev-api:
	cd backend && $(UV) uvicorn app.main:app --reload --port 8000

dev-worker:
	cd backend && $(UV) python -m app.ingest.worker

dev-web:
	cd frontend && API_URL=http://127.0.0.1:8000 npm run dev

test: ## Run every test, and check the pages and questions. Needs Postgres, not an API key
	python3 corpus/build.py --check
	python3 evals/validate.py
	cd backend && $(UV) pytest -n auto
	cd frontend && npx vitest run

lint: ## Check style and types
	cd backend && $(UV) ruff check . && $(UV) ruff format --check . && $(UV) mypy
	cd frontend && npm run lint && npx next typegen && npx tsc --noEmit

gate: ## Fail if retrieval got worse than evals/results/gate.json. Free
	cd backend && $(UV) python -m app.evals gate

ablation: ## Measure what each part of retrieval adds. Downloads a re-ranking model of about 1 GB
	cd backend && $(UV) --group ablation python -m app.evals ablation --split $(SPLIT)

scale: ## Time search with 20 times the pages. Free, takes about 4 minutes
	$(make_side_database)
	cd backend && $(SIDE_DATABASE) $(UV) python -m app.evals scale

redteam: ## Attack the agent. Needs an API key and spends about 5 cents
	$(make_side_database)
	cd backend && $(SIDE_DATABASE) $(UV) python -m app.evals redteam

eval: ## Answer and grade the questions. Needs an API key and SPENDS MONEY. NAME=... SPLIT=dev|test
	cd backend && $(UV) python -m app.evals run $(NAME) --split $(SPLIT)

reproduce: ## Answer the 81 held-out questions seven times, as the README did, and replace its results and tables. About 80 cents
	cd backend && for n in 1 2 3; do \
	  $(UV) python -m app.evals run test-agent-$$n --split test && \
	  $(UV) python -m app.evals run test-plain-$$n --split test --mode plain || exit 1; done
	cd backend && $(UV) python -m app.evals run test-agent-gpt-4o-mini --split test --model gpt-4o-mini
	cd backend && $(UV) python -m app.evals report

up: ## Build and run everything in Docker: http://localhost:3000
	docker compose up --build

down: ## Stop it. The database stays; add `docker compose down -v` to delete it
	docker compose down
