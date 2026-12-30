"""Grade answers by hand, in the terminal. The judge's grade is not shown until you have given yours."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from typing import Any

from app.evals.dataset import RESULTS, load_questions
from app.evals.run import read

PATH = RESULTS / "human_labels.jsonl"
KEYS = {"c": "correct", "p": "partial", "w": "wrong", "r": "refused"}


def human_labels() -> list[dict[str, Any]]:
    return [json.loads(line) for line in PATH.read_text().splitlines()] if PATH.exists() else []


def label(run: str, who: str, count: int) -> None:
    done = {(row["run"], row["id"]) for row in human_labels()}
    answers = read(run)
    left = [q for q in load_questions() if q.id in answers and (run, q.id) not in done]
    random.Random(run).shuffle(left)
    print("c = correct, p = partly, w = wrong, r = it refused, s = skip, q = stop\n")
    for n, question in enumerate(left[:count], start=1):
        print(f"--- {n} of {min(count, len(left))}   asked as {question.persona}\n{question.question}\n")
        print(f"REFERENCE  {question.answer if question.answerable else 'There is no answer. It should say so.'}")
        for need in question.needs:
            print(f"SOURCE     {need.any_of[0].quote}")
        print(f"\nANSWER     {answers[question.id]['text']}\n")
        key = ""
        while key not in (*KEYS, "s", "q"):
            key = input("grade: ").strip().lower()[:1]
        if key == "q":
            break
        if key == "s":
            continue
        row = {"run": run, "id": question.id, "verdict": KEYS[key], "by": who, "at": datetime.now(UTC).isoformat()}
        with PATH.open("a") as file:
            file.write(json.dumps(row) + "\n")
    print(f"{len(human_labels())} labels so far. `python -m app.evals calibrate` compares them with the judge.")
