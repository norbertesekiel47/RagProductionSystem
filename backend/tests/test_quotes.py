"""Finding a quote in a passage, and checking that a sentence's numbers come from its quotes."""

from __future__ import annotations

import pytest

from app.agent.quotes import find_quote, number_problems, numbers, work_out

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
    assert numbers("1,500.00 euros, 07 days, twelve weeks and 2.50%") == {
        "1500", "7", "12", "2.5", "0.025",
    }  # fmt: skip


def test_a_number_that_is_in_no_source_is_reported() -> None:
    assert number_problems("You get 30 days.", ["Staff get 25 days"], None) == ["30 is not in the quoted text"]
    assert number_problems("You get 25 days.", ["Staff get 25 days"], None) == []
    assert number_problems("You get 12 weeks.", ["Staff get twelve weeks"], None) == []


def test_a_worked_out_number_needs_a_calculation_that_gives_it() -> None:
    sources = ["The limit is 500 euros a month"]
    assert number_problems("That is 6,000 euros a year.", sources, "500 * 12") == []
    assert number_problems("That is 7,000 euros a year.", sources, "500 * 12") == ["7000 is not in the quoted text"]
    assert number_problems("That is 6,000 euros a year.", sources, None) == ["6000 is not in the quoted text"]


def test_a_calculation_may_not_bring_in_numbers_of_its_own() -> None:
    problems = number_problems("That is 1,500 euros.", ["The limit is 500 euros"], "500 * 3 = 1500")
    assert problems == ["the calculation uses 3, which is not in the quoted text"]


@pytest.mark.parametrize(
    "calculation",
    [
        "12 * 80",
        "12 * 80 = 960",
        "$80 × 12 people = $960",
        "total = 12 * 80 = 960",
        "80 dollars/person * 12 people ≈ 960 dollars",
    ],
)
def test_a_sum_counts_however_the_model_writes_it(calculation: str) -> None:
    sources = ["We are 12 people", "The limit is $80 per person"]
    assert number_problems("You can expense $960 in total.", sources, calculation) == []
    assert number_problems("You can expense $950 in total.", sources, calculation) == ["950 is not in the quoted text"]


def test_the_result_the_model_claims_is_worked_out_again() -> None:
    sources = ["We are 12 people", "The limit is $80 per person"]
    assert work_out("12 * 80 = 950") == ("12 * 80", 960)
    assert number_problems("In total $950.", sources, "12 * 80 = 950") == ["950 is not in the quoted text"]


@pytest.mark.parametrize("calculation", ["(1 - 0.9997) * 28 * 24 * 60", "(100% - 99.97%) * 28 * 24 * 60"])
def test_a_percentage_and_its_decimal_are_one_number(calculation: str) -> None:
    sources = ["We were at 99.97% over 28 days"]
    for right in ("12.096 minutes", "12.1 minutes", "12 minutes"):
        assert number_problems(f"That is {right}.", sources, calculation) == []
    assert number_problems("That is 12.2 minutes.", sources, calculation) == ["12.2 is not in the quoted text"]
    assert number_problems("That is 15%.", ["3 of 20 people"], "3 / 20") == []
    assert number_problems("That is 16%.", ["3 of 20 people"], "3 / 20") == ["16 is not in the quoted text"]


@pytest.mark.parametrize("calculation", ["500 / 0", "500 +", "1e400", "99999999999999999 * 99999999999999999"])
def test_a_calculation_that_has_no_result_is_a_problem_and_not_a_crash(calculation: str) -> None:
    assert number_problems("That is 500 euros.", ["The limit is 500 euros"], calculation)
