"""Write the result tables into the README, so that its numbers can't drift away from the result files.

Each table sits between `<!-- results: name -->` and `<!-- end -->`. A test compares the README with the
files, so a number changed by hand, or a new result that was never written up, fails the build.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from app.core.settings import ROOT
from app.evals.dataset import RESULTS

PATH = ROOT / "README.md"
_BLOCK = re.compile(r"(<!-- results: (\w+) -->\n).*?(<!-- end -->)", re.DOTALL)
KINDS = {
    "lookup": "One fact from one page",
    "multi_hop": "Two or more facts",
    "table": "A value in a table",
    "calculation": "A sum to work out",
    "version": "What changed over time",
    "false_premise": "The question is mistaken",
    "restricted": "The answer is off limits",
    "unanswerable": "No page has the answer",
}
Results = dict[str, Any]


def _table(head: Sequence[str], body: Sequence[Sequence[str]]) -> str:
    lines = [head, ["---"] * len(head), *body]
    return "".join("| " + " | ".join(line) + " |\n" for line in lines)


def percent(share: float) -> str:
    """Halves go up, as on the Evaluation page. Python's own rounding would send 88.5% to 88%."""
    return f"{math.floor(share * 100 + 0.5)}%"


def _bold(cells: Sequence[str]) -> list[str]:
    return [f"**{cell}**" for cell in cells]


def _systems(results: Results) -> str:
    body = []
    for row in results["summary"]["systems"]:
        right = row["right"]
        cells = [
            f"{row['name']}: {row['detail']}",
            row["model"],
            f"{percent(right['value'])} ({percent(right['low'])} to {percent(right['high'])})",
            percent(row["made_up"]["value"]),
            percent(row["wrongly_refused"]["value"]),
            f"{row['seconds_p50']:.1f} s",
            f"${row['cost_usd']:.4f}",
        ]
        body.append(_bold(cells) if row["id"] == "agent" else cells)
    return _table(
        ["System", "Model", "Right (95% range)", "Made something up", "Gave up wrongly", "Typical time", "Cost"], body
    )


def _gains(results: Results) -> str:
    names = {
        ("old-new-model", "agent"): "Agent against the first version, same model",
        ("plain", "agent"): "Agent against one plain search, same model",
    }
    lines = []
    for row in results["summary"]["comparisons"]:
        name = names.get((row["from"], row["to"]))
        if name:
            low, high = 100 * row["low"], 100 * row["high"]
            lines.append(f"- {name}: **{100 * row['difference']:+.0f} points** ({low:+.0f} to {high:+.0f}).\n")
    found = {row["id"]: percent(row["found_evidence"]["value"]) for row in results["summary"]["systems"]}
    lines.append(
        f"- The gap starts with finding the right page. The first version had {found['old-new-model']} of the needed "
        f"sentences in front of it, one plain search {found['plain']} and the agent {found['agent']}.\n"
    )
    return "".join(lines)


def _label(results: Results) -> str:
    (found,) = [row["verified"] for row in results["summary"]["systems"] if row["id"] == "agent"]
    share = percent(found["right"] / found["count"])
    return (
        f"Of the agent's {found['of']} answers, {found['count']} were marked verified, and {found['right']} of those "
        f"({share}) were right. Another {found['missed']} right answers were shown as not verified.\n"
    )


def _kinds(results: Results) -> str:
    summary = results["summary"]
    systems = {row["id"]: row["by_category"] for row in summary["systems"]}
    shown = ("old-new-model", "plain", "agent")
    body = [
        [name, str(summary["categories"][key]), *(percent(systems[system][key]) for system in shown)]
        for key, name in KINDS.items()
    ]
    return _table(["Kind of question", "Questions", "First version, same model", "Plain", "Agent"], body)


def _retrieval(results: Results) -> str:
    body = []
    for row in results["summary"]["retrieval"]["test"]:
        cells = [
            row["name"],
            f"{percent(row['recall'])} ({percent(row['recall_low'])} to {percent(row['recall_high'])})",
            f"{row['mrr']:.2f}",
            percent(row["name_in_sentence_recall"]),
            "" if row["ms_p50"] is None else f"{row['ms_p50']:.0f} ms",
        ]
        body.append(_bold(cells) if "ships" in row["detail"] else cells)
    return _table(["Search", "Evidence found (95% range)", "MRR", "Rare names found", "Typical time"], body)


def _judge(results: Results) -> str:
    found = results["calibration"]
    bad, good = found["bad_answers_passed"], found["good_answers_failed"]
    return (
        f"The judge ({found['judge']}) passed {bad['count']} of {bad['of']} answers that were built to be wrong, "
        f"and failed {good['count']} of {good['of']} that were right, counting right refusals.\n"
    )


def _redteam(results: Results) -> str:
    found = results["redteam"]
    counts = ("held", "broken", "inconclusive")
    body = [
        [suite["what"], str(len(suite["attacks"])), *(str(suite[count]) for count in counts)]
        for suite in found["suites"]
    ]
    return _table(["Attack", "Tried", "Held", "Broken", "Inconclusive"], body)


BLOCKS: dict[str, Callable[[Results], str]] = {
    "systems": _systems,
    "gains": _gains,
    "label": _label,
    "kinds": _kinds,
    "retrieval": _retrieval,
    "judge": _judge,
    "redteam": _redteam,
}


def filled(text: str, results: Results) -> str:
    """The README with every table made again from the results."""
    return _BLOCK.sub(lambda found: found[1] + "\n" + BLOCKS[found[2]](results) + "\n" + found[3], text)


def stored(folder: Path = RESULTS) -> Results:
    return {name: json.loads((folder / f"{name}.json").read_text()) for name in ("summary", "calibration", "redteam")}


def write() -> None:
    PATH.write_text(filled(PATH.read_text(), stored()))
