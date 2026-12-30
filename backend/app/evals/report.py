"""Put the results of every system side by side, for the README and the evaluation page.

A system that ran three times counts each question once, as the share of its runs that got it right.
Intervals come from resampling the questions, because which questions were asked is the main source of luck.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import mean
from typing import Any

from app.core.settings import settings
from app.evals.dataset import RESULTS, load_questions, pages
from app.evals.metrics import interval, paired_interval, percentile, recall
from app.evals.run import read
from app.evals.score import Scored, load_scored


@dataclass(frozen=True)
class SystemRow:
    id: str
    name: str
    detail: str
    model: str
    runs: tuple[str, ...]
    # Answers made only to measure time, one after another. The first version answered the whole test with four
    # copies running at once, which made each one slower.
    timed: str | None = None


SYSTEMS = (
    SystemRow(
        "old",
        "First version",
        "five fixed steps, as it was in June",
        "gpt-4o-mini",
        ("test-old-gpt-4o-mini",),
        timed="timing-old-gpt-4o-mini",
    ),
    SystemRow(
        "old-new-model",
        "First version",
        "the same code on today's model",
        "gpt-6-luna",
        ("test-old-gpt-6-luna",),
        timed="timing-old-gpt-6-luna",
    ),
    SystemRow("plain", "Plain", "one search, one answer", "gpt-6-luna", tuple(f"test-plain-{n}" for n in (1, 2, 3))),
    SystemRow(
        "agent-old-model",
        "Agent",
        "today's code on June's model",
        "gpt-4o-mini",
        tuple(f"test-agent-gpt-4o-mini-{n}" for n in (1, 2, 3)),
    ),
    SystemRow("agent", "Agent", "what ships", "gpt-6-luna", tuple(f"test-agent-{n}" for n in (1, 2, 3))),
)
COMPARED = (("old", "agent"), ("old-new-model", "agent"), ("old", "agent-old-model"), ("plain", "agent"))

Measure = Callable[[Scored], float | None]  # None when a question has no say in this measure


def _right(item: Scored) -> float:
    return float(item.right)


def _made_up(item: Scored) -> float:
    return float(item.made_up)


def _wrongly_refused(item: Scored) -> float | None:
    return float(item.wrongly_refused) if item.question.answerable else None


def _rightly_refused(item: Scored) -> float | None:
    return None if item.question.answerable else float(item.verdict == "refused")


def _found_evidence(item: Scored) -> float | None:
    return recall(item.answer["read"], 10_000) if item.question.needs and item.question.answerable else None


def per_question(runs: Sequence[Sequence[Scored]], measure: Measure) -> dict[str, float]:
    values: dict[str, list[float]] = defaultdict(list)
    for run in runs:
        for item in run:
            value = measure(item)
            if value is not None:
                values[item.question.id].append(value)
    return {key: mean(found) for key, found in values.items()}


def _share(runs: Sequence[Sequence[Scored]], measure: Measure) -> dict[str, float]:
    values = list(per_question(runs, measure).values())
    low, high = interval(values)
    return {"value": round(mean(values), 4), "low": round(low, 4), "high": round(high, 4)}


def describe(system: SystemRow, runs: Sequence[Sequence[Scored]]) -> dict[str, Any]:
    every = [item for run in runs for item in run]
    restricted = [item for item in every if item.question.category == "restricted"]
    verified = [item for item in every if item.answer["status"] == "verified"]
    unmarked = [item for item in every if item.answer["status"] == "unverified" and item.right]
    categories: dict[str, list[float]] = defaultdict(list)
    for item in every:
        categories[item.question.category].append(float(item.right))
    answers = read(system.timed).values() if system.timed else [item.answer for item in every]
    seconds = [answer["seconds"] for answer in answers]
    return {
        "id": system.id,
        "name": system.name,
        "detail": system.detail,
        "model": system.model,
        "runs": len(runs),
        "questions": len(runs[0]),
        "right": _share(runs, _right),
        "right_per_run": [sum(item.right for item in run) for run in runs],
        "made_up": _share(runs, _made_up),
        "wrongly_refused": _share(runs, _wrongly_refused),
        "rightly_refused": _share(runs, _rightly_refused),
        "found_evidence": _share(runs, _found_evidence),
        "restricted_answered": {"count": sum(item.verdict != "refused" for item in restricted), "of": len(restricted)},
        "verified": {
            "count": len(verified),
            "right": sum(item.right for item in verified),
            "missed": len(unmarked),
            "of": len(every),
        },
        "timed": len(seconds),
        "seconds_p50": round(percentile(seconds, 0.5), 2),
        # One in twenty can't be read from fewer than twenty.
        "seconds_p95": round(percentile(seconds, 0.95), 2) if len(seconds) >= 20 else None,
        "cost_usd": round(mean(item.answer["cost_usd"] for item in every), 6),
        "errors": sum(item.answer["error"] is not None for item in every),
        "by_category": {key: round(mean(values), 4) for key, values in sorted(categories.items())},
    }


def compare(first: dict[str, float], second: dict[str, float]) -> dict[str, float]:
    keys = sorted(first.keys() & second.keys())
    a, b = [first[key] for key in keys], [second[key] for key in keys]
    low, high = paired_interval(a, b)
    return {"difference": round(mean(b) - mean(a), 4), "low": round(low, 4), "high": round(high, 4)}


def _dev_experiments() -> list[dict[str, Any]]:
    """Every system tried on the dev questions, in the order they were tried."""
    notes = json.loads((RESULTS / "dev_experiments.json").read_text())
    out = []
    for name, note in notes.items():
        run = load_scored(name, "dev")
        cost = round(mean(item.answer["cost_usd"] for item in run), 6)
        out.append(
            {"name": name, "note": note, "right": sum(item.right for item in run), "of": len(run), "cost_usd": cost}
        )
    return out


def _read(name: str) -> Any:
    path = RESULTS / name
    return json.loads(path.read_text()) if path.exists() else None


def build() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    questions, corpus = load_questions(), pages().values()
    loaded = {system.id: [load_scored(name, "test") for name in system.runs] for system in SYSTEMS}
    by_question = {key: per_question(runs, _right) for key, runs in loaded.items()}
    summary = {
        "made_at": datetime.now(UTC).date().isoformat(),
        "judge": settings.judge_model,
        "questions": {split: sum(q.split == split for q in questions) for split in ("dev", "test")},
        "categories": dict(sorted(Counter(q.category for q in questions if q.split == "test").items())),
        "pages": {"all": len(corpus), "current": sum(page["current"] for page in corpus)},
        "systems": [describe(system, loaded[system.id]) for system in SYSTEMS],
        "comparisons": [{"from": a, "to": b, **compare(by_question[a], by_question[b])} for a, b in COMPARED],
        "retrieval": {split: _read(f"ablation.{split}.json") for split in ("dev", "test")},
        "dev_experiments": _dev_experiments(),
    }
    return summary, _by_question(loaded)


def _by_question(loaded: dict[str, list[list[Scored]]]) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for system, runs in loaded.items():
        for item in (item for run in runs for item in run):
            question = item.question
            row = rows.setdefault(
                question.id,
                {
                    "id": question.id,
                    "category": question.category,
                    "person": question.persona,
                    "question": question.question,
                    "reference": question.answer,
                    "answers": {},
                },
            )
            row["answers"].setdefault(system, []).append(
                {
                    "text": item.answer["text"],
                    "status": item.answer["status"],
                    "verdict": item.verdict,
                    "right": item.right,
                    "reason": item.reason,
                }
            )
    return list(rows.values())
