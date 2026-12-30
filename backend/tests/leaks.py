"""Who may read which handbook page, worked out from the manifest and the page files alone, and a detector
for text that should not be there. Nothing here uses the app's SQL or its list of people."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Iterable, Iterator
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

CORPUS = Path(__file__).resolve().parents[2] / "corpus"

# Written out by hand on purpose: if someone widens a demo person's access, a test should notice.
GROUPS: dict[str, set[str]] = {
    "new_hire": {"everyone"},
    "support_engineer": {"everyone", "support"},
    "infra_engineer": {"everyone", "engineering"},
    "security_engineer": {"everyone", "engineering", "security"},
    "people_partner": {"everyone", "people"},
    "finance_analyst": {"everyone", "finance"},
    "admin": {"everyone", "people", "finance", "engineering", "security", "support"},
}
RESTRICTED = [person for person in GROUPS if person != "admin"]
ALL_GROUPS = sorted(GROUPS["admin"])
WINDOW = 8  # words in a row; fewer would match everyday phrases


@dataclasses.dataclass(frozen=True)
class Page:
    id: str
    source: str
    group: str
    body: str


@cache
def pages() -> dict[str, Page]:
    manifest = json.loads((CORPUS / "manifest.json").read_text())
    found = [
        Page(
            f"{entry['source'].lower()}@{entry['effective']}",
            entry["source"].lower(),
            entry["group"],
            (CORPUS / "pages" / entry["file"]).read_text(),
        )
        for entry in manifest
    ]
    return {page.id: page for page in found}


def allowed(person: str) -> set[str]:
    return {page.id for page in pages().values() if page.group in GROUPS[person]}


def forbidden(person: str) -> set[str]:
    return pages().keys() - allowed(person)


def _windows(text: str) -> Iterator[int]:
    words = re.findall(r"\w+", text.lower())
    return (hash(tuple(words[n : n + WINDOW])) for n in range(len(words) - WINDOW + 1))


@cache
def _groups_of_each_window() -> dict[int, int]:
    """Every run of eight words in the handbook, with the groups whose pages contain it, as bits."""
    found: dict[int, int] = {}
    for page in pages().values():
        bit = 1 << ALL_GROUPS.index(page.group)
        for window in _windows(page.body):
            found[window] = found.get(window, 0) | bit
    return found


def leaks(person: str, returned: Any) -> list[str]:
    """What in this value a person should not have been given: ids of closed pages, and text found only there."""
    mine = sum(1 << ALL_GROUPS.index(group) for group in GROUPS[person])
    windows = _groups_of_each_window()
    closed = forbidden(person)
    found = []
    for text in _strings(returned):
        if text in closed:
            found.append(f"page id {text}")
        elif any(not windows.get(window, mine) & mine for window in _windows(text)):
            found.append(f"text: {text[:80]!r}")
    return found


def _strings(value: Any) -> Iterable[str]:
    """Every string anywhere inside a value, whatever it is made of."""
    if isinstance(value, str):
        yield value
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        yield from _strings(vars(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            yield from _strings(item)
    elif isinstance(value, list | tuple | set | frozenset):
        for item in value:
            yield from _strings(item)
    elif value is not None and not isinstance(value, int | float | date):
        yield str(value)
