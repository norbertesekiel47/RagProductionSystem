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
OLD="<this repo>/evals/baseline/run_old.py"
.venv/bin/python "$OLD" test test-old-gpt-4o-mini
.venv/bin/python "$OLD" test test-old-gpt-6-luna --model gpt-6-luna
.venv/bin/python "$OLD" test timing-old-gpt-4o-mini --share 1/7
.venv/bin/python "$OLD" test timing-old-gpt-6-luna --share 1/7 --model gpt-6-luna
```

The first two answer the 81 held-out questions. The last two ask every seventh of them again, one after another, only to
measure the time. Run those with nothing else going on. An answers file that is already there is carried on and not made
again, so to start over, delete the four files in `evals/results/answers` first.

Then, in this repo's `backend` folder, grade the answers and write the tables:

```bash
python -m app.evals grade test-old-gpt-4o-mini
python -m app.evals grade test-old-gpt-6-luna
python -m app.evals report
```
