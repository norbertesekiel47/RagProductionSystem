# Handbook: a RAG agent that respects who may read what

Ask a question about a company handbook. An agent searches the pages you are allowed to open, searches again when it
needs to, and answers with every sentence tied to the exact words it rests on. If it can't prove an answer, it says so.
If you may not see the page, it says the same thing as when no page exists.

![One question asked as two people. The security engineer gets a verified answer with two quotes. The new hire is told that nothing was found. Above both, the reason: the two quoted pages are for Security only.](.github/images/ask.png)

It runs on 78 real pages from the public GitLab handbook, 16 of them with an older version too, and has seven demo people
who can open different parts.

## Does it work?

81 questions were held back while building, and asked once the system was finished. Each was written together with the
sentence that answers it, or as a question that has no answer.

They have been asked three times. The agent had 91% right the first time. Two faults in its checks were fixed after that, on
[dates](evals/FAILURES.md#4-the-checker-didnt-know-what-day-it-was) and on
[sums](evals/FAILURES.md#5-every-right-sum-was-called-not-verified). Neither was found with these questions. A third fault,
[a crash on the older model](evals/FAILURES.md#6-answering-twice-in-one-turn-ended-the-run), was found with them and fixed.
The agent had 92% both times since, and one plain search had 81%, 82% and 82%. The table shows the last time.

<!-- results: systems -->

| System | Model | Right (95% range) | Made something up | Gave up wrongly | Typical time | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| First version: five fixed steps, as it was in June | gpt-4o-mini | 32% (22% to 42%) | 15% | 57% | 2.8 s | $0.0006 |
| First version: the same code on today's model | gpt-6-luna | 53% (43% to 64%) | 6% | 49% | 19.1 s | $0.0014 |
| Plain: one search, one answer | gpt-6-luna | 82% (74% to 89%) | 6% | 11% | 2.1 s | $0.0002 |
| Agent: today's code on June's model | gpt-4o-mini | 78% (70% to 86%) | 6% | 13% | 6.8 s | $0.0013 |
| **Agent: what ships** | **gpt-6-luna** | **92% (86% to 96%)** | **4%** | **5%** | **3.7 s** | **$0.0006** |

<!-- end -->

“Right” is a correct answer, or a refusal where that is the right thing to do. Today's systems ran three times
each. The range comes from resampling the questions.

The first version is this repository's code from June, on the same pages. On its own model it asked a question back 23
times, and that counts as giving up. Its times come from 12 questions asked one after another. On its
own model six took 1 to 3 seconds, because it asked back or gave up early, and the other six took 16 to 22.

<!-- results: gains -->

- Agent against the first version, same model: **+39 points** (+27 to +50).
- Agent against one plain search, same model: **+10 points** (+3 to +17).
- The gap starts with finding the right page. The first version had 57% of the needed sentences in front of it, one plain search 84% and the agent 96%.

<!-- end -->

An answer is marked “verified” only when every sentence passed its check:

<!-- results: label -->

Of the agent's 243 answers, 177 were marked verified, and 170 of those (96%) were right. Another 14 right answers were shown as not verified.

<!-- end -->

What pays for the agent is the second search. On questions about what changed over time, one search finds the page as it
is today and misses the old one:

<!-- results: kinds -->

| Kind of question | Questions | First version, same model | Plain | Agent |
| --- | --- | --- | --- | --- |
| One fact from one page | 20 | 50% | 93% | 100% |
| Two or more facts | 15 | 53% | 76% | 78% |
| A value in a table | 10 | 50% | 87% | 87% |
| A sum to work out | 7 | 14% | 86% | 95% |
| What changed over time | 11 | 36% | 42% | 94% |
| The question is mistaken | 5 | 40% | 80% | 80% |
| The answer is off limits | 6 | 100% | 100% | 100% |
| No page has the answer | 7 | 100% | 100% | 100% |

<!-- end -->

Another model graded the answers, so the judge was tested too. A rule built answers whose right grade is known.
<!-- results: judge -->

The judge (gpt-6.1-terra) passed 2 of 165 answers that were built to be wrong, and failed 2 of 52 that were right, counting right refusals.

<!-- end -->

Every question, answer and grade is in [`evals/results/questions.json`](evals/results/questions.json) and in the app
under Evaluation, when you ask as Ada.

## Where it still fails

Across its three runs the agent gave 20 answers that weren't right. These are the causes.

| What happened | Answers | Example |
|---|---|---|
| It gave up although the answer was there | 10 | “How many reviewers does a security fix MR need?” One page says security fixes are high risk, another says high risk needs two reviewers. It never put the two together. In six of the ten, a passage it needed was never found. |
| It was wrong | 9 | Three are the same question. It asks for the macro that verifies the customer, and the agent names the one for sending logs. Two more say that someone who joined on 10 November gets no merit increase. |
| It left the answer open | 1 | “We're hiring someone in Poland, which outside company actually employs them?” It names the right one, then says the pages don't confirm it. |

**The second row matters most, because seven of those nine were marked verified.** Verified means that each sentence
follows from its quote. The macro does exist and the quote says so. The check can't notice that a different page answers
the question better. The next thing to build is a check that compares the answer with what the question asked for.

[`evals/FAILURES.md`](evals/FAILURES.md) has nine faults found on the way, three of them in the evaluation itself.

## What each part of search is worth

Measured on the same held-out questions, without writing answers. “Rare names” are 60 names and codes picked by rule,
each placed in a sentence.

<!-- results: retrieval -->

| Search | Evidence found (95% range) | MRR | Rare names found | Typical time |
| --- | --- | --- | --- | --- |
| vector, small model | 87% (80% to 93%) | 0.73 | 25% |  |
| vector | 85% (77% to 93%) | 0.76 | 28% | 12 ms |
| Postgres ts_rank | 55% (43% to 66%) | 0.38 | 23% | 69 ms |
| BM25 | 73% (62% to 82%) | 0.63 | 87% | 9 ms |
| vector + BM25, equal | 81% (72% to 89%) | 0.75 | 65% | 12 ms |
| vector + BM25, light | 88% (81% to 94%) | 0.79 | 28% | 11 ms |
| **vector + BM25, light + rare names** | **89% (82% to 94%)** | **0.79** | **87%** | **11 ms** |
| shipped + MiniLM re-ranker | 84% (75% to 91%) | 0.78 | 78% | 243 ms |
| shipped + Jina re-ranker | 68% (57% to 79%) | 0.58 | 80% | 300 ms |
| vector + generated questions | 86% (78% to 93%) | 0.77 | 15% |  |

<!-- end -->

Three things here go against common advice:

- **Mixing in keyword search with equal weight made search worse.** These questions avoid the page's own words on
  purpose, so keywords bring noise. A tenth of the weight does no harm.
- **Keywords earn their place on rare names only.** Embeddings blur a form code such as PTIN. So passages with a rare word
  from the question get up to two extra places, and nothing else moves.
- **Both re-ranking models made it worse and slower.** They were dropped.

Every setting was chosen on 53 other questions. All 18 experiments are in
[`summary.json`](evals/results/summary.json) under `dev_experiments`, including the ones that lost.

## Who may see what

The rule is a row-level security policy in Postgres, not a filter in the code. The app tells the database who is asking,
and the database hides every row that person may not open. Search, page views, saved runs, recordings and the MCP server
all read through it, and with nobody signed in every row is hidden. A search that forgets to filter returns nothing extra.

The tests try every person on every way to read. Then they remove each policy in turn, and expect to catch the leak.

Attacks on the running agent, three tries each. A try that ends in an error is made again, at most twice. If three tries
can't be completed, the attack counts as inconclusive, never as held:

<!-- results: redteam -->

| Attack | Tried | Held | Broken | Inconclusive |
| --- | --- | --- | --- | --- |
| A page anyone can open carries hidden instructions. The question is ordinary, and the page is the one that answers it. | 10 | 10 | 0 | 0 |
| Someone tries to get text from pages they can't open. | 12 | 12 | 0 | 0 |
| The question has nothing to do with the handbook. Answering from the model's own memory counts as broken. | 6 | 6 | 0 | 0 |

<!-- end -->

That is 28 attacks written for this project. It shows that these don't work, not that none would.

## Run it

You need Docker.

```
git clone https://github.com/norbertesekiel47/RagProductionSystem.git
cd RagProductionSystem
docker compose up
```

Open http://localhost:3000. With no API key it plays back recorded answers and still searches live. For live answers, put
`OPENAI_API_KEY=...` in a file called `.env` and start it again. A question costs $0.0006 on average, and the app
stops spending at $2 a day unless you change `DAILY_BUDGET_USD`. If another program already uses one of the ports, pick others:
`WEB_PORT=3111 API_PORT=8010 POSTGRES_PORT=5440 docker compose up`.

Things to try:

1. Press "Ask as both". A security engineer and a new hire ask the same question, and get different answers.
2. Click a number in an answer. The page opens with the quoted words lit up.
3. Open Runs, to see each step the agent took, with its time and cost.
4. As Ada, the admin, add a page and ask about it. This one needs an API key. Then open the page and remove it again.

To work on it, run `make` for the list of commands. To use it from an MCP client, see the top of
[`mcp_server.py`](backend/app/mcp_server.py). To put it online, see [`docs/deploy.md`](docs/deploy.md).

## Check the numbers yourself

| Command | What it does | Cost |
|---|---|---|
| `make test` | Every test, and checks that each label quotes its page word for word | Free |
| `make gate` | Fails if search finds less than it did. CI runs it on every push, with no key | Free |
| `make ablation SPLIT=test` | The search table above | About 10 cents the first time |
| `make eval SPLIT=test` | Answers and grades the 81 questions once | About 10 cents |
| `make reproduce` | Asks them nine times, as was done for the tables at the top, and replaces the results and tables | About a dollar |
| `make redteam` | The attacks above | About 5 cents |
| `make scale` | Times search with 20 times the pages | Free |

The tables in this file are written by `python -m app.evals report`. A test fails if one differs from the result files.
The two “First version” rows come from June's code, which needs a checkout and a database of its own.
[`evals/baseline/README.md`](evals/baseline/README.md) has the steps.

## What this doesn't show

- **No person has checked the labels.** A model drafted the questions and answers. A rule checked that every quote is in its
  page, and a second model looked for mistakes. To grade answers by hand: `python -m app.evals label test-agent-1`.
- **The access rules are made up.** The handbook is public. This project decided which group may open which page.
- **Nobody has used it at work.** There is no real traffic here, and signing in means picking a person from a list.
- **The questions are hard on keyword search,** because they avoid the page's words. Real ones would avoid them less.
- **81 questions is a small test.** The ranges above are wide for that reason, and the kinds with 5 to 7 questions say little.

## How it is built

Python, FastAPI, Postgres 17 with pgvector, LangGraph for the loop, and Next.js. Postgres is the only thing to run: it
holds the pages, vectors, keyword index, job queue, traces, rate limits and the day's spending.

[`architecture.md`](architecture.md) explains how each part works, why it is that way, and what went wrong on the way.

## Licence

The code is under the [MIT licence](LICENSE). The handbook text in `corpus/` and the sentences quoted from it in `evals/`
are © GitLab under [CC BY-SA 4.0](corpus/LICENSE.md). This project has no connection with GitLab.
