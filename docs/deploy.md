# Putting the demo online

Four things have to run: Postgres 17 with pgvector, the API, the worker and the web app. One command, `setup`,
runs once before the API and the worker. It creates the tables, the two database roles and the demo people, and
loads the handbook pages. It is safe to run again.

Only the web app needs a public address. It passes `/api` on to the API, so the session cookie belongs to one site.

## Before the first time

The server gets the code from GitHub, so what you want to run has to be there. CI has to be green for it too: open the
Actions tab after the push and wait for the five jobs.

## One server

This is the simplest way, and the one to start with. You need a server with Docker, ports 80 and 443 open, and a
domain name that points to it. The five containers use about 350 MB of memory when idle. Building the images needs more.

This set-up was tested on one machine, with `localhost` as the address. It has not been run on a public server.

1. Clone the repository on the server and write a `.env` file next to `docker-compose.yml`:

   ```
   SITE_ADDRESS=handbook.example.com
   SESSION_SECRET=      # openssl rand -hex 32
   POSTGRES_PASSWORD=   # openssl rand -hex 24, and a different one for each of the next two
   APP_ROLE_PASSWORD=
   WORKER_ROLE_PASSWORD=
   OPENAI_API_KEY=      # leave empty to serve recorded answers only
   DAILY_BUDGET_USD=1.00
   ```

2. Start it:

   ```
   docker compose -f docker-compose.yml -f deploy/docker-compose.public.yml up --detach --build
   ```

3. Check it from another machine:

   ```
   curl https://handbook.example.com/api/session
   ```

   `"live"` says whether there is an API key, and `"public"` has to be `true`.

Caddy gets the https certificate. The API, the web app and Postgres listen only on the server's own 127.0.0.1.
To update, pull the new code and run step 2 again.

Choose `POSTGRES_PASSWORD` before the first start. Postgres reads it only when it creates its data folder. The other two
are set again at every start. Use letters and digits, because the passwords go into an address.

Three roles use the database, and each service gets only its own password. The API reads through the access rules. The
worker may change every page. The owner creates the tables and is used by `setup` alone. The defaults for the API and
the worker are in this repository, so the public file refuses to start until you set your own.

## The settings that matter in public

`deploy/docker-compose.public.yml` sets the first four. On another host, set them yourself.

| Setting | Value | Why |
|---|---|---|
| `SESSION_SECRET` | a long random value | It signs the tokens. Anyone who knows it can sign in as anyone, and the default is in this repository. |
| `SECURE_COOKIES` | `true` | The cookie is then sent over https only. With this on, the API refuses to start with the default secret. |
| `PUBLIC_DEMO` | `true` | Every visitor can sign in as the knowledge admin. This stops them from adding or removing pages, and tells them that other visitors can see their questions. |
| `TRUST_FORWARDED_FOR` | `true` only behind your own proxy | See below. |
| `DAILY_BUDGET_USD` | what you can afford to lose every day | A call that would pass it is refused before it is sent. Set a limit in your OpenAI account too. |
| `QUESTIONS_PER_MINUTE`, `QUESTIONS_PER_DAY` | 6 and 60 | Counted for each demo person at each address. |
| `KEEP_RUNS_DAYS` | 30 | Questions and finished jobs are deleted after this. Until then the admin can read all of them, and in the demo every visitor can be the admin. |

**The caller's address.** With `TRUST_FORWARDED_FOR=true` the API counts questions by the last address in
`X-Forwarded-For`. That is right behind the Caddy set-up above, because Caddy replaces the header with the address it
saw. It is wrong with no proxy in front, because then a visitor can send any address they like. With `false`, the API
sees only the web app's address, so all visitors who pick the same demo person share one limit. That is safe, but one
busy visitor can use it up for the others.

## A container host instead

The images also fit a host such as Fly.io or Railway, with the web app there or on Vercel. This way has not been
tried. What it needs:

- **Postgres** with pgvector, and an owner who may run `CREATE EXTENSION` and create roles. `OWNER_DATABASE_URL` is
  `postgresql://owner:password@host:5432/database` for `setup`, and only `postgresql://host:5432/database` for the API and
  the worker. They sign in as roles that own nothing, and should never hold the owner's password.
- **One backend image**, built from the root of the repository with `-f backend/Dockerfile`, and used three times:
  - `python -m app.cli setup` before each release
  - `uvicorn app.main:app --host 0.0.0.0 --port 8000`, with the health check at `/api/health`
  - `python -m app.ingest.worker`, without a port. Run at least one, even when nobody can add pages: it also deletes old questions.
- **The web app** from `frontend/`, with `API_URL` set to the API's address. It is read when the app runs, so one image
  works everywhere.
- **Time.** An answer can take 60 seconds (`AGENT_MAX_SECONDS`), and it is streamed. The host has to allow a request that
  long. On Vercel that is the function's maximum duration.
- **`TRUST_FORWARDED_FOR=false`**, unless you have checked what the last address in the header is. Fly.io writes the
  app's own address last. When Vercel calls an API somewhere else, the last address can be Vercel's.

## The MCP server

It is not part of the set-up above. Over HTTP it is a fourth use of the same image:

```
python -m app.mcp_server --http --host 0.0.0.0 --port 8001 --allow-host mcp.example.com
```

Each request needs `Authorization: Bearer <token>`, and has the same limits and the same budget as the web app.
`python -m app.cli token new_hire` prints a token, which lasts as long as a session (`SESSION_HOURS`).

## What a real company would replace

- **The demo people.** Anyone can be anyone here. Single sign-on goes into `backend/app/api/session.py`. The rest of the
  app trusts only the signed user id, so it does not change.
- **The groups.** This project made them up. They would come from the company's directory, into the `users` table.
- **The default role passwords.** Set `APP_ROLE_PASSWORD` and `WORKER_ROLE_PASSWORD`.
- **The database.** Use a managed one with backups. Here there are none. The pages can be loaded again, but questions and
  uploaded pages cannot.
- **Watching it.** Set `OTLP_ENDPOINT` to send traces to a collector, and add alerts. Here nobody is told when it fails.
