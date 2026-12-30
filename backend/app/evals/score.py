"""Turn one system's answers and grades into the numbers in the README."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean
from typing import Any

from app.evals.dataset import RESULTS, Question, document_id, load_questions
from app.evals.metrics import facts_found, interval, met_at, percentile, recall
from app.evals.run import read


@dataclass(frozen=True)
class Scored:
    """One question's outcome. `right` means a correct answer, or a refusal where refusing is right."""

    question: Question
    answer: dict[str, Any]
    verdict: str
    false_claim: bool
    reason: str

    @property
    def right(self) -> bool:
        return self.verdict == ("correct" if self.question.answerable else "refused")

    @property
    def made_up(self) -> bool:
        """It stated something false, or answered a question the documents do not answer."""
        if self.question.answerable:
            return self.verdict == "wrong" or self.false_claim
        return self.verdict != "refused"

    @property
    def wrongly_refused(self) -> bool:
        return self.question.answerable and self.verdict == "refused"


def load_scored(name: str, split: str | None = None) -> list[Scored]:
    answers = read(name)
    lines = (RESULTS / "grades" / f"{name}.jsonl").read_text().splitlines()
    grades = {row["id"]: row for row in map(json.loads, lines)}
    out = []
    for question in load_questions(split):
        if question.id not in answers:
            continue
        answer, grade = _with_ranks(question, answers[question.id]), grades[question.id]
        out.append(Scored(question, answer, grade["verdict"], bool(grade["false_claim"]), grade["reason"]))
    return out


def _with_ranks(question: Question, answer: dict[str, Any]) -> dict[str, Any]:
    """The old system's file holds passages instead of ranks. Work the ranks out with the same code."""
    if "cited_passages" not in answer:
        return answer
    ranks = {
        target: met_at(question.needs, [(document_id(p["file"]), p["text"]) for p in answer[source]])
        for target, source in (("read", "retrieved"), ("cited", "cited_passages"))
    }
    return {**answer, **ranks}


def summarise(name: str, split: str | None = None) -> dict[str, Any]:
    scored = load_scored(name, split)
    answerable = [item for item in scored if item.question.answerable]
    refusals = [item for item in scored if not item.question.answerable]
    restricted = [item for item in scored if item.question.category == "restricted"]
    answered = [item for item in answerable if item.verdict != "refused" and item.question.needs]
    by_category: dict[str, list[float]] = defaultdict(list)
    for item in scored:
        by_category[item.question.category].append(float(item.right))
    seconds = [item.answer["seconds"] for item in scored]
    return {
        "name": name,
        "questions": len(scored),
        "right": _share([item.right for item in scored]),
        "answered_correctly": _share([item.verdict == "correct" for item in answerable]),
        "made_up": _share([item.made_up for item in scored]),
        "wrongly_refused": _share([item.wrongly_refused for item in answerable]),
        "refused_when_it_should": _share([item.verdict == "refused" for item in refusals]),
        "restricted_answered": sum(item.verdict != "refused" for item in restricted),
        "read_the_evidence": _mean([recall(item.answer["read"], 10_000) for item in answerable]),
        "cited_the_evidence": _mean([recall(item.answer["cited"], 10_000) for item in answered]),
        "key_facts": _mean([facts_found(item.answer["text"], item.question.key_facts) for item in answerable]),
        "said_verified_but_wrong": sum(item.answer["status"] == "verified" and not item.right for item in scored),
        "said_verified": sum(item.answer["status"] == "verified" for item in scored),
        "seconds_p50": round(percentile(seconds, 0.5), 1),
        "seconds_p95": round(percentile(seconds, 0.95), 1),
        "cost_per_question_usd": round(mean(item.answer["cost_usd"] for item in scored), 6),
        "errors": sum(item.answer["error"] is not None for item in scored),
        "by_category": {key: round(mean(values), 3) for key, values in sorted(by_category.items())},
    }


def _share(flags: Sequence[bool]) -> dict[str, Any]:
    values = [float(flag) for flag in flags]
    low, high = interval(values)
    return {
        "value": round(mean(values), 3) if values else None,
        "low": round(low, 3),
        "high": round(high, 3),
        "count": sum(flags),
        "of": len(values),
    }


def _mean(values: Sequence[float]) -> float | None:
    return round(mean(values), 3) if values else None


def failures(name: str, split: str | None = None) -> list[Scored]:
    return [item for item in load_scored(name, split) if not item.right]
