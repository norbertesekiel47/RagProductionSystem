# The old system, as a baseline

The first version of this repo (commit `f7a3065`) had five fixed agents, an in-memory keyword index and a
three-part validator. These scripts run that code, unchanged, on the same pages and questions as the new one.

```bash
git worktree add ../rag-old f7a3065
cd ../rag-old/backend && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
createdb rag_old                                 # any Postgres 17 with pgvector
export DATABASE_URL=postgresql+psycopg://… OPENAI_API_KEY=…
.venv/bin/alembic upgrade head
.venv/bin/python <this repo>/evals/baseline/seed_old.py 12
.venv/bin/python <this repo>/evals/baseline/run_old.py test old-gpt-4o-mini
```

Then `python -m app.evals grade old-gpt-4o-mini` in this repo's `backend` folder scores it.
