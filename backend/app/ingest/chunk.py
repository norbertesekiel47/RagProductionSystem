"""Split a Markdown page into passages that follow its headings.

Every passage is an exact slice of the page, so a quote found in a passage can be highlighted in the
page. A long table is cut between rows and each part repeats the header row.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

TARGET = 1_400  # characters, about 350 tokens
LIMIT = 2_200

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_ITEM = re.compile(r"^\s*([-*+]|\d+[.)])\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Passage:
    heading: str
    kind: str
    body: str
    start: int
    end: int


@dataclass(frozen=True)
class _Unit:
    """A piece that should not be cut: a paragraph, a list item, a code block or a table row."""

    kind: str
    start: int
    end: int

    @property
    def size(self) -> int:
        return self.end - self.start


def split_page(title: str, text: str) -> list[Passage]:
    passages: list[Passage] = []
    for heading, units in _sections(title, text):
        for kind, group in _runs(units):
            packed = _pack_table(text, group) if kind == "table" else _pack_text(text, group)
            passages.extend(Passage(heading, kind, body, start, end) for body, start, end in packed)
    return passages


def _sections(title: str, text: str) -> Iterator[tuple[str, list[_Unit]]]:
    """Yield (heading path, units) for each stretch of text under one heading."""
    stack: list[tuple[int, str]] = []
    units: list[_Unit] = []
    offset, fence_start = 0, -1
    open_text = False

    def path() -> str:
        return " > ".join([title, *(name for _, name in stack)])

    for line in text.splitlines(keepends=True):
        start, offset = offset, offset + len(line)
        end = start + len(line.rstrip())
        if fence_start >= 0:
            if _FENCE.match(line):
                units.append(_Unit("text", fence_start, end))
                fence_start = -1
            continue
        if _FENCE.match(line):
            fence_start, open_text = start, False
            continue
        heading = _HEADING.match(line)
        if heading:
            if units:
                yield path(), units
            units, open_text = [], False
            level = len(heading.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading.group(2).rstrip().rstrip("#").rstrip()))
        elif not line.strip():
            open_text = False
        elif line.lstrip().startswith("|"):
            units.append(_Unit("table", start, end))
            open_text = False
        elif open_text and not _ITEM.match(line):
            units[-1] = _Unit("text", units[-1].start, end)
        else:
            units.append(_Unit("text", start, end))
            open_text = True
    if fence_start >= 0:
        units.append(_Unit("text", fence_start, len(text.rstrip())))
    if units:
        yield path(), units


def _runs(units: list[_Unit]) -> Iterator[tuple[str, list[_Unit]]]:
    """Group neighbours of the same kind. A short lead-in stays with the table it introduces."""
    group: list[_Unit] = []
    for unit in units:
        if group and group[-1].kind != unit.kind:
            yield group[0].kind, group
            group = []
        group.append(unit)
    if group:
        yield group[0].kind, group


def _pack_text(text: str, units: list[_Unit]) -> Iterator[tuple[str, int, int]]:
    pieces = [piece for unit in units for piece in (_cut_long(text, unit) if unit.size > LIMIT else [unit])]
    start = end = -1
    for piece in pieces:
        if start >= 0 and piece.end - start > TARGET:
            yield text[start:end], start, end
            start = -1
        if start < 0:
            start = piece.start
        end = piece.end
    if start >= 0:
        yield text[start:end], start, end


def _cut_long(text: str, unit: _Unit) -> Iterator[_Unit]:
    """Cut an oversized paragraph after a sentence, or at a space when a sentence is oversized too."""
    start = unit.start
    while unit.end - start > LIMIT:
        window = text[start : start + TARGET]
        ends = [match.end() for match in _SENTENCE_END.finditer(window)]
        cut = ends[-1] if ends else (window.rfind(" ") + 1 or TARGET)
        yield _Unit(unit.kind, start, start + len(text[start : start + cut].rstrip()))
        start += cut
    yield _Unit(unit.kind, start, unit.end)


def _pack_table(text: str, rows: list[_Unit]) -> Iterator[tuple[str, int, int]]:
    ruled = len(rows) > 1 and set(text[rows[1].start : rows[1].end]) <= set("|-: \t")
    header = text[rows[0].start : rows[1].end] + "\n" if ruled else ""
    body = rows[2:] if ruled else rows
    if not body:
        yield text[rows[0].start : rows[-1].end], rows[0].start, rows[-1].end
        return
    start = end = -1
    for row in body:
        if start >= 0 and len(header) + row.end - start > TARGET:
            yield header + text[start:end], start, end
            start = -1
        if start < 0:
            start = row.start
        end = row.end
    yield header + text[start:end], start, end
