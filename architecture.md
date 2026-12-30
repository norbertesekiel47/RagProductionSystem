# Architecture

People ask questions about a company handbook. Each answer comes from the pages that person may open, and every
sentence points to the exact words it rests on. This document says how that works and why it was built this way.
Measured results are in the [README](README.md).

```mermaid
flowchart LR
    browser[Web app<br/>Next.js] -->|signed cookie| api[API<br/>FastAPI]
    client[MCP client] -->|signed token| mcp[MCP server]
    api --> loop
    mcp --> loop
    subgraph loop[Agent loop]
        decide[Model picks a tool] --> act[Tool runs as the person asking]
        act --> decide
        decide --> check[Check every sentence]
        check -->|one repair| decide
    end
    act -->|role: rag_app| pg[(Postgres 17<br/>pgvector<br/>row-level security)]
    api -->|adds a job| pg
    worker[Ingestion worker] -->|role: rag_worker| pg
    decide -.-> openai[OpenAI]
    check -.-> openai
```

One database does everything: pages, vectors, keyword index, job queue, traces, rate limits and the day's spending.
There is no Redis, no separate vector store and no message broker to keep in step with it.

## Who may see what

The rule lives in Postgres, not in the application. `backend/migrations/versions/0001_init.sql` holds all of it.

1. Signing in gives a signed token with a user id in it and nothing else.
2. Each request opens a transaction and tells Postgres that user id (`Database.reading_as` in `core/db.py`).
3. A policy on `documents`, `chunks` and `chunk_terms` looks up that user's groups and hides every row they don't
   share a group with. With no user set, every row is hidden.

What follows from that:

- **A forgotten filter can't leak.** A search, a tool call, a trace and the MCP server all read through the same policy.
- **The app can't raise anyone's access.** It says who is asking. It can't say which groups they are in.
- **Taking a group away works at once.** Groups are read on every request, not stored in the token.
- **Closing a page closes its past.** When a new version is for fewer people, the older versions close to everyone else on
  the day it starts. The app asks the database to do that before its first read of a day, so it can't be late, and if it
  fails nothing is read. Opening a page to more people doesn't open what it used to say.
- **Two people can be asked at once.** A browser holds up to two sessions, each signed by the server: the person who is
  signed in, and one beside them for a comparison. Each request names the one it is for (`X-Acting-As`). The header only
  picks between those two. Without it the second one is never meant, and for any other name the API answers 409.
- **Two tabs can't mix people up.** They share the cookies, so a tab can find someone else signed in. It then gets that
  409 and signs its own person in again.
- **Scores don't leak either.** BM25 counts only the pages the person can see, so a score says nothing about hidden ones.
- **Old answers follow the rule.** A saved run lists the passages it read. If you lose access to one, the run disappears.
- **A refusal gives nothing away.** The app says the same thing for a page you may not open and a page that doesn't exist.
  "What made the difference", above two answers side by side, is worked out in the browser from the pages the other person
  was allowed to read. The server never says it.

The API refuses to start if its database role could bypass the policies. The tests in `test_access*.py` try every person
on every way to read, then remove each policy in turn and expect the same tests to find the leak.

The model has no tool that runs SQL. Tool arguments reach the database only as query parameters.

## Search

`retrieval/search.py`. One search does three things on one connection:

1. **Vectors:** the 40 nearest passages (`text-embedding-3-large` at 512 dimensions, half precision, HNSW index).
2. **Keywords:** BM25 written in SQL over `chunk_terms`, one row per word per passage.
3. **Fusion:** the two rankings are combined, with keywords at a tenth of the weight of vectors. The best 6 passages are
   kept. Up to 2 more are added if they contain a rare word from the question, such as a product name or a form code.

Pages have versions with dates. A search uses the version in force today unless the agent asks for another day.

Each number above was chosen on the 53 development questions. The README has the table, including what was tried and
dropped: two re-ranking models, equal weights, Postgres's own text ranking and generated questions.

**With more pages.** At today's size, 2,411 passages, Postgres reads every vector in about 2.5 ms and ignores the index.
`make scale` fills a second database with 20 times as many (48,220) and asks 134 questions as two people:

| | New hire, opens 22,760 | Admin, opens all |
|---|---|---|
| Vector step with the index | 2.8 ms | 2.6 ms |
| Vector step reading everything | 30.7 ms | 38.4 ms |
| Top 10 the same as reading everything | 90% | 99% |
| Whole search | 62 ms | 94 ms |

Times are medians. The index finds fewer of the right passages for someone who can open less, because Postgres drops the
hidden rows after the index returns them. `hnsw.iterative_scan` keeps it looking until it has enough, and
`hnsw.ef_search = 400` makes it look wider. The copied passages have slightly moved vectors, so this measures speed and
how well the index works. It says nothing about answer quality with more pages.

## The agent

`agent/graph.py`. It is one loop with one model, built with LangGraph. The model has five tools: `search`, `read_more`,
`compare_versions`, `calculate` and `finish`. It has to stop at 6 steps, 60,000 tokens or 60 seconds, whichever comes
first. When one runs out, only `finish` is offered. Every call the model makes gets a reply, even one that is ignored,
because the provider refuses a conversation with an unanswered call in it.

**Checking an answer** (`agent/verify.py`). First come checks that need no model:

- the quoted passage was read during this run
- the quoted words are really in it
- every number in the sentence is in the quote, or is the result of a calculation whose inputs are. The code works the
  calculation out again, and shows its own result

Then a second model call reads each sentence next to its passage and says whether the passage proves it, and whether
the whole question was answered. If something fails, the agent gets one chance to fix it. An answer is called
**verified** only when every check ran and passed. A check that errors or times out makes it **unverified**, never verified.

`agent/plain.py` is the simple alternative: one search, one answer, the same check. It exists so that the evaluation can
ask whether the loop is worth its cost.

## Adding and removing a page

The admin's upload becomes a row in `jobs`. A worker takes it with `FOR UPDATE SKIP LOCKED` and holds it by a lease that
it keeps renewing. If the worker dies, the lease runs out and another worker takes the job. The page, its passages and
the "done" mark are written in one transaction, so a page is never half there or added twice.

Removing goes through the same queue, because only the worker may change pages. It deletes one version and every saved
run that read it, and the version before it is in force again. A finished job keeps no page text, so no copy is left.
The bundled pages are loaded once for each edition of the set, so one that was removed stays removed after a restart.

## Traces, limits and spending

- **Traces.** Each step of a run is saved with its input, time, tokens and cost, and sent as an OpenTelemetry span if
  `OTLP_ENDPOINT` is set. Page text isn't copied into a trace. The app reads it again under the viewer's own access.
- **Runs that end early.** If the visitor leaves or the model fails, the steps so far are saved as a run marked "cut off".
- **Rate limits.** Counted in Postgres for each person at each address, so every copy of the API shares them.
- **Spending cap.** Before a model call, the most it could cost is reserved from the day's budget in a single `UPDATE`.
  If it doesn't fit, the call isn't made. The app then plays recorded answers or shows search results.
- **A public demo.** Anyone can sign in as the admin there, so `PUBLIC_DEMO=true` stops uploads and tells visitors that
  others can see their questions.

## Decisions

**One agent instead of five.** The first version had five named agents: retrieval, summarization, calculation, domain
expert and synthesis. Four of them never called a model, and the calculator never ran. Their fixed order also couldn't
search a second time after reading the first results. One loop that can search again is less code.

**Row-level security instead of filters in the code.** The first version passed the caller's access levels from the
request into each query. One endpoint forgot to, and any caller could claim any level. The cost of the new way is some
care with query plans, described below.

**Keyword search in a plain table.** Postgres's full-text index is skipped under row-level security, because the `@@`
operator isn't marked leakproof: Postgres won't run it before the policy. Plain text equality is leakproof. So
`chunk_terms` has one row per word, and BM25 comes from joins on an ordinary index.

**No re-ranking model.** Two were measured. Both put worse passages in the first five than the vector ranking alone,
and both add a large model to run.

**Verified or not, with nothing in between.** A confidence score invites people to pick their own threshold. The app
says that every check passed, or that one didn't and which.

**Recorded answers.** With no API key, the app plays back stored runs. The passages are still read from the database
under the viewer's own access, so a recording can't show a page they can't open.

## What was learned the hard way

Format: date, what failed → why → what to do.

- 2026-12-29 Keyword search read every row, although it had a GIN index → `tsvector @@ tsquery` isn't leakproof, so
  row-level security keeps it out of the index → store words in a table and join on equality.
- 2026-12-29 BM25 took far longer than it should → Postgres inlined the `totals` CTE and counted the table once per row →
  mark it `AS MATERIALIZED`.
- 2026-12-29 Adding a re-ranking model made search worse → probably because they were trained on short web passages, and
  these are policy sections with tables (not tested) → measure before adding one.
- 2026-12-29 Searches for names such as "PTIN" failed → embeddings blur rare names, and in a full sentence the common
  words outvote them. Giving rare words a full vote pushed better passages out → add up to two places for them at the end.
- 2026-12-29 Some answers ran out of time on a busy network → one stuck connection used the whole 60 seconds → each call
  gives up after 25 seconds, 5 to connect, and is tried again.
- 2026-12-29 The web app ignored `API_URL` in Docker → Next.js fixes rewrites when it builds → pass requests on in a
  route handler, which reads the address when it runs.
- 2026-12-29 Keyword search became about ten times slower after a few searches on the same connection → Postgres switched
  to one plan for every word list, and that plan suits none of them → set `plan_cache_mode=force_custom_plan` for the
  app's connections (`core/db.py`).
- 2026-12-29 The retrieval gate passed with the rare-name step switched off → it only tried names on their own, which
  plain BM25 finds anyway → also try each name inside a sentence.
- 2026-12-30 The checker turned down 17% of right answers about a rule that began on December 10 (20 of 120) → it was
  given the day a rule starts but not today's date, so it guessed that the rule had not begun → send the date with the
  evidence (3 of 240 after). The same failure hides in any prompt that compares days.
- 2026-12-30 A page was restricted, and its old text stayed open to everyone → access was set for each version alone →
  narrow the older versions when a newer one starts, on that day and not only when it is added.
- 2026-12-30 With two tabs open as two people, one tab asked as the other's person → a cookie belongs to the browser, not
  to a tab → send the person the tab shows with each request, and refuse when it isn't the cookie's.
- 2026-12-30 The label "verified" was missing from every right sum → the model writes "12 * 80 = 960" and the check
  refused the equals sign, and no score looked at the label → read what the model really writes, and measure the label too.
- 2026-12-30 Two of 81 questions died with an error from the provider → the model called `finish` twice in one turn and only
  the first call got a reply, and the stand-in model in the tests accepted that → reply to every call, and let the
  stand-in refuse what the real one refuses.
- 2026-12-30 The retrieval gate scored held-out questions → it loaded every question → anything that a change is adjusted
  to must load the development questions only.
- 2026-12-30 Buttons stayed too small for a finger → the touch sizes stood in the first stylesheet, and later files with rules
  of the same weight won → `touch.css` holds them and is loaded last.
- 2026-12-30 After two people were asked the same question, the second one stayed signed in, next to a page only the first
  may open → there was one session, so asking as someone else meant becoming them → hold a second one beside it.
- 2026-12-30 The tests hung now and then → the cleanup between two tests waited for a row on the event loop, while a run in
  the same loop held that row and could not go on → anything that can wait for a lock runs in a thread.

## Where things are

| Folder | What is in it |
|---|---|
| `backend/app/core` | settings, sign-in, database access, limits, tracing |
| `backend/app/retrieval` | search |
| `backend/app/agent` | the loop, its tools, the checks, the simple alternative |
| `backend/app/ingest` | cutting pages into passages, the job queue, the worker |
| `backend/app/llm` | the only code that talks to OpenAI, prices, the budget, embeddings |
| `backend/app/runs` | answering one question from start to end, saved runs, recordings |
| `backend/app/api` | the HTTP routes |
| `backend/app/evals` | evaluation, ablation, red team, the retrieval gate |
| `backend/app/mcp_server.py` | the same search and answers as MCP tools |
| `frontend/app` | the web app |
| `corpus` | 78 handbook pages and 16 older versions, where each came from, and their embeddings |
| `evals` | questions, attacks, results |
| `verify` | 16 rules the code must keep, the test behind each, and the faults planted to see that test fail |

## Known limits

- **Sign-in is a demo.** You pick a person. Single sign-on would replace `api/session.py`, and nothing behind it would change.
- **The access groups are invented.** The handbook is public. This project assigned pages to groups to have something to protect.
- **The model provider sees the text** of the passages it is asked about. OpenAI is asked not to store it (`store: false`).
- **A person's groups are checked, not their location or role.** A rule for one country can be read by everyone who can open the page.
- **English only,** both the keyword index and the questions it was tested with.
- **Leaving early doesn't stop the model call that is running.** If a visitor closes the tab, the agent makes no further
  calls, but the current one is finished and paid for.
- **Two tables with only a blank line between them are read as one.** The second gets the first one's column names. One page
  in the handbook has this.
