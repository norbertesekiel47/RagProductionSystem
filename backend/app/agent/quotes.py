"""Find a quote in a passage, and check that a sentence's numbers come from its quotes."""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

from app.agent.calculator import ExpressionError, calculate, shown

_WORD = re.compile(r"\S+")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SAME = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "\u00a0": " "})
_NUMBER_WORDS = {
    word: str(value)
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "  # noqa: SIM905
        "sixteen seventeen eighteen nineteen twenty".split()
    )
}
_NUMBER_WORDS |= {"once": "1", "twice": "2", "half": "50", "thirty": "30", "forty": "40", "fifty": "50"}
_NUMBER_WORDS |= {"sixty": "60", "ninety": "90"}
# Unit conversions a person does without a source: days in a week, months in a year and so on.
_CONVERSIONS = {"7", "12", "24", "52", "60", "100", "365"}


def find_quote(body: str, quote: str) -> tuple[int, int] | None:
    """Where the quote sits in the passage, ignoring case, spacing and curly quotes.

    A quote that is slightly off is moved to the longest run of its words that really is in the passage,
    if that run is most of the quote. What gets shown is always the passage's own text.
    """
    wanted = _fold(quote).strip(" \t\n\"'.…")
    if len(wanted) < 3:
        return None
    text = _fold(body)
    pattern = r"\s+".join(re.escape(word) for word in wanted.split())
    exact = re.search(pattern, text)
    if exact:
        return exact.start(), exact.end()

    places = list(_WORD.finditer(text))
    words = wanted.split()
    match = SequenceMatcher(None, [place.group() for place in places], words, autojunk=False).find_longest_match()
    if match.size >= 5 and match.size >= 0.7 * len(words):
        return places[match.a].start(), places[match.a + match.size - 1].end()
    return None


def _fold(text: str) -> str:
    """Lower case, one character for one, so a place in the result is the same place in the text."""
    return "".join(low if len(low := char.lower()) == 1 else char for char in text.translate(_SAME))


def numbers(text: str) -> set[str]:
    """Every number in the text, digits or words, written one way: 1,500.00 becomes 1500."""
    found = {_plain(match) for match in _NUMBER.findall(text)}
    found |= {_NUMBER_WORDS[word] for word in re.findall(r"[a-z]+", text.lower()) if word in _NUMBER_WORDS}
    return found


def _plain(number: str) -> str:
    text = number.replace(",", "")
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return text.lstrip("0") or "0"


def unsupported_numbers(text: str, sources: Iterable[str], calculation: str | None) -> list[str]:
    """Numbers in a sentence that are in none of its sources and are not the result of its calculation."""
    known: set[str] = set()
    for source in sources:
        known |= numbers(source)
    problems: list[str] = []
    if calculation:
        strange = numbers(calculation) - known - _CONVERSIONS
        if strange:
            problems.extend(f"{number} (used in the calculation)" for number in sorted(strange))
        try:
            result = calculate(calculation)
            known |= {_plain(shown(result)), _plain(str(int(result)))} | numbers(calculation)
        except ExpressionError as error:
            problems.append(f"the calculation: {error}")
    digits = {_plain(match) for match in _NUMBER.findall(text)}
    return problems + sorted(digits - known)
