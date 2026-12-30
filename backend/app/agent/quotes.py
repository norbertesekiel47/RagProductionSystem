"""Find a quote in a passage, and check that a sentence's numbers come from its quotes."""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from app.agent.calculator import ExpressionError, calculate

_WORD = re.compile(r"\S+")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_PERCENT = re.compile(r"\s*(?:%|per ?cent\b)", re.IGNORECASE)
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
# Numbers a person uses without a source: days in a week, months in a year and so on. 1 and 100 are the whole of
# something, as in 1 - 0.999.
_CONVERSIONS = {"1", "7", "12", "24", "52", "60", "100", "365"}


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
    """Every number in the text, digits or words, written one way: 1,500.00 becomes 1500, and 5% is also 0.05."""
    found = {form for forms in _written(text).values() for form in forms}
    found |= {_NUMBER_WORDS[word] for word in re.findall(r"[a-z]+", text.lower()) if word in _NUMBER_WORDS}
    return found


def _written(text: str) -> dict[str, set[str]]:
    """Each number written in digits, with the forms that mean the same."""
    found: dict[str, set[str]] = {}
    for match in _NUMBER.finditer(text):
        number = _plain(match.group())
        forms = found.setdefault(number, {number})
        if _PERCENT.match(text, match.end()):
            forms.add(_plain(f"{Decimal(number) / 100:f}"))
    return found


def _plain(number: str) -> str:
    text = number.replace(",", "")
    text = text.rstrip("0").rstrip(".") if "." in text else text
    text = text.lstrip("0") or "0"
    return f"0{text}" if text.startswith(".") else text


def work_out(calculation: str) -> tuple[str, Decimal]:
    """The arithmetic in it, and the result. A model often writes "12 * 80 = 960". What stands after the equals sign
    is its own claim, so it is left out and worked out again here."""
    sides = [side.strip() for side in re.split(r"[=≈]", calculation)]
    expression = next((side for side in sides if re.search(r"\d", side)), calculation)
    return expression, calculate(expression)


def number_problems(text: str, sources: Iterable[str], calculation: str | None) -> list[str]:
    """What is wrong with the numbers in a sentence. Each must be in a source or be the result of its calculation."""
    known: set[str] = set()
    for source in sources:
        known |= numbers(source)
    problems: list[str] = []
    result = None
    if calculation:
        try:
            expression, result = work_out(calculation)
        except ExpressionError as error:
            problems.append(f"the calculation can't be checked: {error}")
        else:
            inputs = _written(expression)
            problems += [
                f"the calculation uses {number}, which is not in the quoted text"
                for number, forms in sorted(inputs.items())
                if not forms & (known | _CONVERSIONS)
            ]
            known |= inputs.keys()
    problems += [
        f"{number} is not in the quoted text"
        for number, forms in sorted(_written(text).items())
        if not forms & known and not (result is not None and any(_rounds_to(result, form) for form in forms))
    ]
    return problems


def _rounds_to(result: Decimal, number: str) -> bool:
    """12.096 may be called 12.1 or 12. A count may also be cut to whole ones: 12.9 full days are 12."""
    places = Decimal(1).scaleb(-len(number.partition(".")[2]))
    return Decimal(number) in (abs(result).quantize(places, ROUND_HALF_UP), Decimal(int(abs(result))))
