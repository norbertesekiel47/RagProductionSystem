"""The evaluation questions, and what each one needs in order to be answered."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from app.core.settings import ROOT

EVALS = ROOT / "evals"
RESULTS = EVALS / "results"
QUESTIONS = EVALS / "questions.jsonl"


@dataclass(frozen=True)
class Source:
    document_id: str
    quote: str


@dataclass(frozen=True)
class Need:
    """One fact the answer rests on, and every place that states it."""

    fact: str
    any_of: tuple[Source, ...]


@dataclass(frozen=True)
class Question:
    id: str
    split: str
    category: str
    persona: str
    question: str
    expected: str
    answer: str
    key_facts: tuple[tuple[str, ...], ...]
    needs: tuple[Need, ...]

    @property
    def answerable(self) -> bool:
        return self.expected == "answer"


@cache
def pages() -> dict[str, dict[str, Any]]:
    manifest = json.loads((ROOT / "corpus" / "manifest.json").read_text())
    return {page["file"]: page for page in manifest}


def document_id(file: str) -> str:
    page = pages()[file]
    return f"{page['source'].lower()}@{page['effective']}"


def is_current(document: str) -> bool:
    return any(document == document_id(file) and page["current"] for file, page in pages().items())


def load_questions(split: str | None = None, path: Path = QUESTIONS) -> list[Question]:
    questions = []
    for line in path.read_text().splitlines():
        row = json.loads(line)
        if split not in (None, "all", row["split"]):
            continue
        needs = tuple(
            Need(need["fact"], tuple(Source(document_id(s["file"]), s["quote"]) for s in need["any_of"]))
            for need in row["needs"]
        )
        facts = tuple(tuple(spellings) for spellings in row.get("key_facts") or [])
        questions.append(
            Question(
                row["id"], row["split"], row["category"], row["persona"], row["question"], row["expected"],
                row["answer"], facts, needs,
            )
        )  # fmt: skip
    return questions
