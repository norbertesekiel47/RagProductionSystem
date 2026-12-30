"""Finding a quote in a passage, and checking that a sentence's numbers come from its quotes."""

from __future__ import annotations

import pytest

from app.agent.quotes import find_quote, numbers, unsupported_numbers

BODY = "Staff get 25 days of paid leave.\n\nThe manager’s approval is “required” before you book any travel abroad."


def quoted(body: str, quote: str) -> str | None:
    place = find_quote(body, quote)
    return body[place[0] : place[1]] if place else None


@pytest.mark.parametrize(
    ("quote", "shown"),
    [
        ("25 days of paid leave", "25 days of paid leave"),
        ("staff GET 25 Days", "Staff get 25 days"),
        ('The manager\'s approval is "required"', "The manager’s approval is “required"),
        ("paid   leave.\nThe manager's", "paid leave.\n\nThe manager’s"),
        ("“Staff get 25 days of paid leave.”", "Staff get 25 days of paid leave"),
    ],
    ids=["exact", "case", "curly quotes", "whitespace", "wrapped in quotes"],
)
def test_finds_the_quote_and_shows_the_passages_own_text(quote: str, shown: str) -> None:
    assert quoted(BODY, quote) == shown


def test_a_near_miss_is_moved_to_the_words_that_are_really_there() -> None:
    near = 'manager\'s approval is "required" before you book any trips'
    assert quoted(BODY, near) == "manager’s approval is “required” before you book any"


def test_a_near_miss_never_shows_the_models_own_wording() -> None:
    shown = quoted(BODY, 'The manager\'s approval is "required" before you book any holiday')
    assert shown is not None
    assert "holiday" not in shown


@pytest.mark.parametrize(
    "quote",
    ["", "a", "..", "Staff get 30 weeks of unpaid leave", "Contractors get nothing at all", "leave 25 paid of days"],
    ids=["empty", "one letter", "only dots", "half right", "not there", "right words, wrong order"],
)
def test_rejects_a_quote_that_is_too_short_or_not_there(quote: str) -> None:
    assert find_quote(BODY, quote) is None


@pytest.mark.parametrize(
    "before",
    ["🎉🎉 Hooray. ", "Café Zürich, naïve résumé. ", "👩‍👩‍👧 family. ", "STRASSE straße. ", "İstanbul office. "],
    ids=["emoji", "accents", "joined emoji", "sharp s", "letter that grows in lower case"],
)
def test_offsets_point_at_the_right_text_after_unusual_characters(before: str) -> None:
    assert quoted(f"{before}Staff get 25 days of paid leave.", "25 days of paid leave") == "25 days of paid leave"


def test_numbers_are_read_one_way_whatever_their_form() -> None:
    assert numbers("1,500.00 euros, 07 days, twelve weeks and 2.50%") == {"1500", "7", "12", "2.5"}


def test_a_number_that_is_in_no_source_is_reported() -> None:
    assert unsupported_numbers("You get 30 days.", ["Staff get 25 days"], None) == ["30"]
    assert unsupported_numbers("You get 25 days.", ["Staff get 25 days"], None) == []
    assert unsupported_numbers("You get 12 weeks.", ["Staff get twelve weeks"], None) == []


def test_a_worked_out_number_needs_a_calculation_that_gives_it() -> None:
    sources = ["The limit is 500 euros a month"]
    assert unsupported_numbers("That is 6,000 euros a year.", sources, "500 * 12") == []
    assert unsupported_numbers("That is 7,000 euros a year.", sources, "500 * 12") == ["7000"]
    assert unsupported_numbers("That is 6,000 euros a year.", sources, None) == ["6000"]


def test_a_calculation_may_not_bring_in_numbers_of_its_own() -> None:
    problems = unsupported_numbers("That is 1,500 euros.", ["The limit is 500 euros"], "500 * 3")
    assert problems == ["3 (used in the calculation)"]


@pytest.mark.parametrize("calculation", ["500 / 0", "500 +", "1e400", "99999999999999999 * 99999999999999999"])
def test_a_calculation_that_has_no_result_is_a_problem_and_not_a_crash(calculation: str) -> None:
    assert unsupported_numbers("That is 500 euros.", ["The limit is 500 euros"], calculation)
