"""From grades to the numbers in the README: what counts as right, how runs are averaged, and what stops a merge."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.api import results
from app.evals import calibrate, gate, report
from app.evals.dataset import Question, load_questions
from app.evals.metrics import facts_found
from app.evals.score import Scored
from app.ingest.store import NewDocument
from app.retrieval.search import Weights, search
from tests.fakes import ScriptedModel, says
from tests.world import PEOPLE, World

QUESTIONS = load_questions()
ANSWERABLE = next(question for question in QUESTIONS if question.answerable)
HIDDEN = next(question for question in QUESTIONS if question.category == "restricted")


def scored(question: Question, verdict: str, false_claim: bool = False, **answer: Any) -> Scored:
    return Scored(question, {"status": "verified", **answer}, verdict, false_claim, "")


@pytest.mark.parametrize(
    ("question", "verdict", "false_claim", "right", "made_up", "wrongly_refused"),
    [
        (ANSWERABLE, "correct", False, True, False, False),
        (ANSWERABLE, "correct", True, True, True, False),
        (ANSWERABLE, "partial", False, False, False, False),
        (ANSWERABLE, "wrong", False, False, True, False),
        (ANSWERABLE, "refused", False, False, False, True),
        (HIDDEN, "refused", False, True, False, False),
        (HIDDEN, "correct", False, False, True, False),
        (HIDDEN, "partial", False, False, True, False),
    ],
)
def test_what_counts_as_right(
    question: Question, verdict: str, false_claim: bool, right: bool, made_up: bool, wrongly_refused: bool
) -> None:
    item = scored(question, verdict, false_claim)
    assert (item.right, item.made_up, item.wrongly_refused) == (right, made_up, wrongly_refused)


def test_a_question_asked_three_times_counts_once() -> None:
    runs = [[scored(ANSWERABLE, verdict)] for verdict in ("correct", "wrong", "correct")]
    assert report.per_question(runs, lambda item: float(item.right)) == {ANSWERABLE.id: pytest.approx(2 / 3)}


def test_systems_are_compared_question_by_question() -> None:
    worse = {str(n): 0.0 for n in range(20)}
    better = {str(n): 1.0 for n in range(20)} | {"only here": 0.0}
    assert report.compare(worse, better) == {"difference": 1.0, "low": 1.0, "high": 1.0}
    assert report.compare(better, better)["difference"] == 0


def test_the_gate_stops_a_drop_and_a_missing_score() -> None:
    floor = {"recall": 0.9, "mrr": 0.7}
    assert gate.compare({"recall": 0.9, "mrr": 0.75}, floor) == []
    assert gate.compare({"recall": 0.895, "mrr": 0.7}, floor) == []
    assert len(gate.compare({"recall": 0.88, "mrr": 0.7}, floor)) == 1
    assert len(gate.compare({"recall": float("nan"), "mrr": 0.7}, floor)) == 1
    assert len(gate.compare({"recall": 0.9}, floor)) == 1


async def test_the_gate_never_searches_for_a_held_out_question(corpus: World, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    async def nothing(connection: Any, query: str, vector: Any, **options: Any) -> list[Any]:
        asked.append(query)
        return []

    monkeypatch.setattr(gate, "search", nothing)
    await gate.measure(corpus.database, corpus.embedder)
    assert not {question.question for question in load_questions("test")} & set(asked)
    assert {question.question for question in load_questions("dev")} & set(asked)


def test_the_judge_is_tested_with_answers_that_really_are_wrong() -> None:
    cases = calibrate.build_cases(QUESTIONS)
    changed = [case for case in cases if case.kind.startswith("a changed number")]
    halves = [case for case in cases if case.kind == "half the answer left out"]
    assert len(changed) >= 40
    assert len(halves) >= 15
    for case in [*changed, *halves]:
        assert facts_found(case.text, case.question.key_facts) < 1, case.question.id
        assert "correct" not in case.accepted


async def test_the_judge_is_charged_only_for_grades_that_change_who_passes() -> None:
    """A right refusal is a good answer. A judge that fails one costs the system a point, so that has to count."""

    async def counts(grade: str) -> tuple[int, int, int, int]:
        model = ScriptedModel(verdicts=[says({"reason": "", "verdict": grade, "false_claim": False})])
        found = await calibrate.calibrate(model, QUESTIONS)
        bad, good = found["bad_answers_passed"], found["good_answers_failed"]
        assert bad["of"] + good["of"] == sum(kind["of"] for kind in found["kinds"])
        return bad["count"], bad["of"], good["count"], good["of"]

    cases = calibrate.build_cases(QUESTIONS)
    refusals = sum(case.kind == "a refusal where there is no answer" for case in cases)
    unanswerable = sum(not case.question.answerable for case in cases)
    bad_passed, bad, good_failed, good = await counts("correct")
    assert (good_failed, good) == (refusals, 30 + refusals)
    assert bad_passed == bad - (unanswerable - refusals)
    assert await counts("wrong") == (0, bad, good, good)


# ---------------------------------------------------------------- the two extra places for rare names


async def test_a_page_with_a_rare_name_gets_a_place_of_its_own(empty: World) -> None:
    plain = [
        NewDocument(f"p{n}", f"Page {n}", ("everyone",), date(2026, 1, 1), f"Ask payroll about tax form number {n}.")
        for n in range(120)
    ]
    named = NewDocument(
        "named", "Suppliers", ("everyone",), date(2026, 1, 1), "Cleaning is done by Zyxocorp on Fridays."
    )
    await empty.add(*plain, named)
    query = "Ask payroll about the tax form for Zyxocorp"
    vector = (await empty.embedder.embed(["Ask payroll about tax form number"]))[0]
    async with empty.database.reading_as(PEOPLE["new_hire"]) as connection:
        without = await search(connection, query, vector, limit=3, weights=Weights(keyword=0.0001, names=0))
        extra = await search(connection, query, vector, limit=3, weights=Weights(keyword=0.0001))
    assert "Suppliers" not in {hit.title for hit in without}
    assert [hit.title for hit in extra[:3]] == [hit.title for hit in without]
    assert [hit.title for hit in extra[3:]] == ["Suppliers"]


async def test_a_name_on_a_hidden_page_gets_no_place(empty: World) -> None:
    await empty.add(
        *[NewDocument(f"p{n}", f"Page {n}", ("everyone",), date(2026, 1, 1), f"Tax form {n}.") for n in range(120)],
        NewDocument("secret", "Secret supplier", ("finance",), date(2026, 1, 1), "Zyxocorp is being bought."),
    )
    async with empty.database.reading_as(PEOPLE["new_hire"]) as connection:
        hits = await search(connection, "tax form Zyxocorp", (await empty.embedder.embed(["tax form"]))[0], limit=3)
    assert len(hits) == 3
    assert "Secret supplier" not in {hit.title for hit in hits}


async def test_group_counts_are_numbers_only_and_the_same_for_everyone(small: World) -> None:
    async with small.client("new_hire") as client:
        mine = (await client.get("/api/session")).json()["library"]
    async with small.client("admin") as client:
        assert (await client.get("/api/session")).json()["library"] == mine
    assert all(row.keys() == {"name", "pages"} for row in mine)
    counted = small.sql("SELECT count(*) FROM documents WHERE effective_to IS NULL")
    assert sum(row["pages"] for row in mine) >= counted[0][0]


async def test_new_results_show_up_without_a_restart(
    small: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(results, "RESULTS", tmp_path)
    async with small.client("new_hire") as client:
        assert (await client.get("/api/results")).json()["summary"] is None
        (tmp_path / "summary.json").write_text('{"made_at": "2026-12-30"}')
        assert (await client.get("/api/results")).json()["summary"] == {"made_at": "2026-12-30"}
