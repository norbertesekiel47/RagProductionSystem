"""Evaluation commands.

check-labels   ask a second model to look for mistakes in the drafted labels
ablation       measure retrieval with each part switched on or off
run            answer the questions with one system, then grade the answers
grade          grade answers that were written earlier, or by the old system
calibrate      give the judge answers whose right grade is known, and count its mistakes
label          grade answers by hand, to compare the judge with a person
redteam        attack the agent, in a database of its own
gate           fail when search got worse than the stored floor. Needs no API key
report         put every system side by side in summary.json and questions.json
show           print the scores of one or more runs side by side, and the failures of the last one
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from app.agent.tools import Toolbox
from app.core.db import Database, database
from app.core.settings import settings
from app.evals import calibrate, gate, judge, label, label_check, redteam, report, score
from app.evals.dataset import RESULTS, load_questions
from app.evals.run import PEOPLE, System, read, run_system
from app.llm.budget import NoLimit
from app.llm.model import OpenAIModel
from app.llm.vectors import Embedder
from app.retrieval.search import Weights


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


def write_report() -> None:
    summary, by_question = report.build()
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    (RESULTS / "questions.json").write_text(json.dumps(by_question, indent=1, ensure_ascii=False) + "\n")
    for system in summary["systems"]:
        right = system["right"]
        print(
            f"{system['name']:14} {system['model']:12} right {right['value']:.1%}"
            f" ({right['low']:.0%} to {right['high']:.0%})"
            f"  made up {system['made_up']['value']:.1%}  {system['seconds_p50']} s  ${system['cost_usd']:.5f}"
        )
    for row in summary["comparisons"]:
        print(f"{row['from']} to {row['to']}: {row['difference']:+.1%} ({row['low']:+.1%} to {row['high']:+.1%})")


async def run_gate(update: bool) -> bool:
    async with bench() as tools:
        return await gate.gate(tools.database, tools.embedder, update=update)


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
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("check-labels")
    command.add_argument("--split", default="all")
    command = commands.add_parser("ablation")
    command.add_argument("--split", choices=("dev", "test"), default="dev")
    commands.add_parser("calibrate")
    commands.add_parser("report")
    command = commands.add_parser("label")
    command.add_argument("run", help="the results to grade, such as agent.1")
    command.add_argument("--by", default="me", help="who is grading")
    command.add_argument("--count", type=int, default=20)
    command = commands.add_parser("redteam")
    command.add_argument("--tries", type=int, default=3)
    command = commands.add_parser("gate")
    command.add_argument("--update", action="store_true", help="store today's scores as the new floor")
    command = commands.add_parser("grade")
    command.add_argument("name")
    command = commands.add_parser("show")
    command.add_argument("names", nargs="+")
    command.add_argument("--split", default=None)
    command.add_argument("--failures", action="store_true")
    command = commands.add_parser("run")
    command.add_argument("name", help="file name for the results")
    command.add_argument("--mode", choices=("agent", "plain"), default="agent")
    command.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    command.add_argument("--model", default=settings.answer_model)
    command.add_argument("--effort", default=settings.answer_effort)
    command.add_argument("--keyword-weight", type=float, default=Weights().keyword)
    command.add_argument("--parallel", type=int, default=4)
    command.add_argument("--limit", type=int, default=0)
    given = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)
    if given.command == "check-labels":
        asyncio.run(check_labels(given.split))
    elif given.command == "ablation":
        asyncio.run(ablation(given.split))
    elif given.command == "calibrate":
        asyncio.run(calibrate_judge())
    elif given.command == "label":
        label.label(given.run, given.by, given.count)
    elif given.command == "report":
        write_report()
    elif given.command == "redteam":
        asyncio.run(red_team(given.tries))
    elif given.command == "gate":
        raise SystemExit(0 if asyncio.run(run_gate(given.update)) else 1)
    elif given.command == "grade":
        asyncio.run(grade(given.name))
    elif given.command == "show":
        show(given.names, given.split, given.failures)
    else:
        system = System(given.name, given.mode, given.model, given.effort, Weights(keyword=given.keyword_weight))
        asyncio.run(run(system, given.split, given.parallel, given.limit))
