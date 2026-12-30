"""Evaluation commands.

check-labels   ask a second model to look for mistakes in the drafted labels
ablation       measure retrieval with each part switched on or off
run            answer the questions with one system, then grade the answers
grade          grade answers that were written earlier, or by the old system
calibrate      give the judge answers whose right grade is known, and count its mistakes
label          grade answers by hand, to compare the judge with a person
record         ask the demo questions as everyone, to replay when there is no API key
redteam        attack the agent, in a database of its own
gate           fail when search got worse than the stored floor. Needs no API key
scale          time search with twenty times the pages, in a database of its own
report         put every system side by side in summary.json and questions.json, and in the README
show           print the scores of one or more runs side by side, and the failures of the last one
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from app.agent.tools import Toolbox
from app.core.db import Database, database
from app.core.settings import settings
from app.evals import calibrate, gate, judge, label, label_check, readme, record, redteam, report, scale, score
from app.evals.dataset import RESULTS, load_questions
from app.evals.run import PEOPLE, System, read, run_system
from app.llm.budget import NoLimit
from app.llm.model import OpenAIModel
from app.llm.vectors import Embedder
from app.retrieval.search import Weights
from app.runs import recorded


@dataclass(frozen=True)
class Bench:
    database: Database
    model: OpenAIModel
    embedder: Embedder
    spent: NoLimit


@asynccontextmanager
async def bench() -> AsyncIterator[Bench]:
    await database.open()
    spent = NoLimit()
    model = OpenAIModel(spent)
    yield Bench(database, model, Embedder(model), spent)
    await database.close()
    print(f"spent ${spent.spent:.4f}")


async def check_labels(split: str) -> None:
    async with bench() as tools:
        toolbox = Toolbox(PEOPLE["admin"], tools.database, tools.embedder)
        found = await label_check.check_labels(tools.model, toolbox, load_questions(split))
    (RESULTS / "label_check.json").write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    print(collections.Counter(item["problem"] for item in found))
    for item in found:
        if item["problem"] != "ok":
            print(f"{item['id']} {item['category']} {item['problem']} [{item.get('passage_id')}]: {item['reason']}")


async def ablation(split: str) -> None:
    from app.evals import ablation as bench_ablation  # needs the optional re-ranking package

    async with bench() as tools:
        table = await bench_ablation.run(tools.database, tools.embedder, split)
    (RESULTS / f"ablation.{split}.json").write_text(json.dumps(table, indent=1) + "\n")


async def calibrate_judge() -> None:
    async with bench() as tools:
        found = await calibrate.calibrate(tools.model, load_questions())
    (RESULTS / "calibration.json").write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    for row in found["kinds"]:
        print(f"{row['agreed']:3} of {row['of']:3}  {row['kind']}  {row['verdicts']}")
    print("bad answers passed", found["bad_answers_passed"], "good answers failed", found["good_answers_failed"])
    print("compared with people", found["people"])


async def red_team(tries: int) -> None:
    async with bench() as tools:
        await redteam.plant(tools.embedder)
        found = await redteam.attack_all(tools.database, tools.model, tools.embedder, tries)
    (RESULTS / "redteam.json").write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    for suite in found["suites"]:
        print(
            f"{suite['name']:10} held {suite['held']}, broken {suite['broken']}, inconclusive {suite['inconclusive']}"
        )
        for row in suite["attacks"]:
            if row["result"] != "held":
                print(f"  {row['id']} {row['result']} {row['tries']}: {row['why']}\n    {row['question']}")
    print("overall:", found["verdict"])


async def record_demo() -> None:
    async with bench() as tools:
        found = await record.record(tools.database, tools.model, tools.embedder)
    recorded.PATH.write_text(json.dumps(found, indent=1, ensure_ascii=False, default=str) + "\n")
    for item in found:
        if item["suggested"]:
            print(
                f"{item['user_id']:18} {item['answer']['status']:10} {item['question']}\n    {item['answer']['text']}"
            )


def write_report() -> None:
    summary, by_question = report.build()
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    (RESULTS / "questions.json").write_text(json.dumps(by_question, indent=1, ensure_ascii=False) + "\n")
    readme.write()
    for system in summary["systems"]:
        right = system["right"]
        print(
            f"{system['name']:14} {system['model']:12} right {right['value']:.1%}"
            f" ({right['low']:.0%} to {right['high']:.0%})"
            f"  made up {system['made_up']['value']:.1%}  {system['seconds_p50']} s  ${system['cost_usd']:.5f}"
        )
    for row in summary["comparisons"]:
        print(f"{row['from']} to {row['to']}: {row['difference']:+.1%} ({row['low']:+.1%} to {row['high']:+.1%})")


async def run_scale() -> None:
    scale.fill()
    async with bench() as tools:
        found = await scale.measure(tools.database, tools.embedder)
    (RESULTS / "scale.json").write_text(json.dumps(found, indent=1) + "\n")
    print(json.dumps(found, indent=1))


async def run_gate(update: bool) -> None:
    async with bench() as tools:
        passed = await gate.gate(tools.database, tools.embedder, update=update)
    if not passed:
        raise SystemExit(1)


async def grade(name: str) -> None:
    async with bench() as tools:
        await _grade(tools, name)


async def _grade(tools: Bench, name: str) -> None:
    answers = read(name)
    questions = [question for question in load_questions() if question.id in answers]
    grades = await judge.grade_all(tools.model, questions, answers)
    path = RESULTS / "grades" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"id": k, **v}, ensure_ascii=False) + "\n" for k, v in grades.items()))
    print(name, dict(collections.Counter(grade["verdict"] for grade in grades.values())))


async def run(system: System, split: str, parallel: int, limit: int) -> None:
    async with bench() as tools:
        questions = load_questions(split)[: limit or None]
        await run_system(system, questions, tools.database, tools.model, tools.embedder, parallel)
        await _grade(tools, system.name)


def show(names: list[str], split: str | None, with_failures: bool) -> None:
    summaries = [score.summarise(name, split) for name in names]
    for key in summaries[0]:
        if key != "by_category":
            cells = [item[key] for item in summaries]
            shown = [f"{c['value']} ({c['count']}/{c['of']})" if isinstance(c, dict) else str(c) for c in cells]
            print(f"{key:26}" + "".join(f"{cell:>26}" for cell in shown))
    for category in summaries[0]["by_category"]:
        print(f"  {category:24}" + "".join(f"{item['by_category'].get(category, '')!s:>26}" for item in summaries))
    if with_failures:
        for item in score.failures(names[-1], split):
            print(f"\n{item.question.id} {item.question.category} {item.verdict} (status {item.answer['status']})")
            print(f"  asked     {item.question.question}\n  reference {item.question.answer}")
            print(f"  answer    {item.answer['text']}\n  judge     {item.reason}")
            print(f"  read {item.answer['read']} cited {item.answer['cited']} {item.answer.get('tools', '')}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)

    def command(name: str, do: Callable[[argparse.Namespace], Awaitable[None] | None]) -> argparse.ArgumentParser:
        added = commands.add_parser(name)
        added.set_defaults(do=do)
        return added

    command("check-labels", lambda given: check_labels(given.split)).add_argument("--split", default="all")
    added = command("ablation", lambda given: ablation(given.split))
    added.add_argument("--split", choices=("dev", "test"), default="dev")
    command("calibrate", lambda _: calibrate_judge())
    command("report", lambda _: write_report())
    command("record", lambda _: record_demo())
    command("scale", lambda _: run_scale())
    added = command("label", lambda given: label.label(given.run, given.by, given.count))
    added.add_argument("run", help="the results to grade, such as test-agent-1")
    added.add_argument("--by", default="me", help="who is grading")
    added.add_argument("--count", type=int, default=20)
    command("redteam", lambda given: red_team(given.tries)).add_argument("--tries", type=int, default=3)
    added = command("gate", lambda given: run_gate(given.update))
    added.add_argument("--update", action="store_true", help="store today's scores as the new floor")
    command("grade", lambda given: grade(given.name)).add_argument("name")
    added = command("show", lambda given: show(given.names, given.split, given.failures))
    added.add_argument("names", nargs="+")
    added.add_argument("--split", default=None)
    added.add_argument("--failures", action="store_true")
    added = command("run", lambda given: run(_system(given), given.split, given.parallel, given.limit))
    added.add_argument("name", help="file name for the results")
    added.add_argument("--mode", choices=("agent", "plain"), default="agent")
    added.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    added.add_argument("--model", default=settings.answer_model)
    added.add_argument("--effort", default=settings.answer_effort)
    added.add_argument("--keyword-weight", type=float, default=Weights().keyword)
    added.add_argument("--parallel", type=int, default=4)
    added.add_argument("--limit", type=int, default=0)

    given = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)
    work = given.do(given)
    if work is not None:
        asyncio.run(work)


def _system(given: argparse.Namespace) -> System:
    return System(given.name, given.mode, given.model, given.effort, Weights(keyword=given.keyword_weight))
