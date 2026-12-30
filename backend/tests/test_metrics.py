"""The evaluation's scores, against values worked out by hand."""

from __future__ import annotations

import pytest

from app.evals.dataset import Need, Source
from app.evals.metrics import (
    covers,
    facts_found,
    interval,
    met_at,
    ndcg,
    paired_interval,
    percentile,
    recall,
    reciprocal_rank,
)

QUOTE = "staff get 25 days of paid leave each full year"  # ten words


def test_a_passage_covers_a_quote_that_it_holds_whole_whatever_the_spacing_and_case() -> None:
    assert covers("Note: Staff  get 25 days\nof paid leave each full YEAR.", QUOTE)


def test_a_passage_covers_a_quote_when_it_holds_six_of_its_ten_words_in_a_row_but_not_five() -> None:
    assert covers("days of paid leave each full", QUOTE)
    assert not covers("of paid leave each full", QUOTE)


def test_three_words_are_never_enough_even_when_they_are_most_of_the_quote() -> None:
    assert not covers("it is paid in full", "is paid in advance")


def test_a_need_is_met_at_the_first_passage_from_the_right_page() -> None:
    needs = [
        Need("leave", (Source("leave@1", "25 days of leave"), Source("faq@1", "25 days off"))),
        Need("cards", (Source("cards@1", "500 euros a month"),)),
    ]
    passages = [
        ("other@1", "25 days of leave"),  # the right words on the wrong page
        ("faq@1", "You get 25 days off."),
        ("leave@1", "You get 25 days of leave."),
    ]
    assert met_at(needs, passages) == [2, None]


def test_recall_is_the_share_of_needs_met_within_k() -> None:
    assert recall([1, 5, None, 6], k=5) == 0.5
    assert recall([1, 5, None, 6], k=6) == 0.75
    assert recall([None], k=5) == 0.0


def test_reciprocal_rank_uses_the_best_rank() -> None:
    assert reciprocal_rank([4, 2, None]) == 0.5
    assert reciprocal_rank([None, None]) == 0.0


def test_ndcg_by_hand() -> None:
    # Gains at ranks 1 and 3: 1/log2(2) + 1/log2(4) = 1.5. Best order, ranks 1 and 2: 1 + 1/log2(3) = 1.63093.
    assert ndcg([1, 3], k=5) == pytest.approx(1.5 / 1.6309297535714575)
    # One need at rank 2 of 2, the other never found: 0.63093 / 1.63093.
    assert ndcg([2, None], k=5) == pytest.approx(0.6309297535714575 / 1.6309297535714575)
    assert ndcg([1, 2], k=5) == pytest.approx(1.0)
    assert ndcg([6], k=5) == 0.0


def test_ndcg_never_passes_one_when_one_passage_meets_two_needs() -> None:
    assert ndcg([1, 1], k=5) == pytest.approx(1.0)
    assert ndcg([2, 2], k=5) == pytest.approx(0.6309297535714575)


def test_facts_found_accepts_any_spelling() -> None:
    facts = [["31 days", "31-day"], ["March 20", "20 March"]]
    assert facts_found("You have a 31-day window.", facts) == 0.5
    assert facts_found("31 days, from 20  march", facts) == 1.0
    assert facts_found("anything", []) == 1.0


def test_percentile_is_a_value_that_was_measured() -> None:
    assert percentile([10, 20, 30, 40], 0.5) == 20
    assert percentile([40, 10, 30, 20], 0.95) == 40
    assert percentile([], 0.5) == 0.0


def test_an_interval_holds_the_mean_and_is_the_same_every_time() -> None:
    values = [0.0, 1.0] * 50
    low, high = interval(values)
    # The mean is 0.5 and its standard error is 0.5 / sqrt(100) = 0.05, so expect about 0.40 to 0.60.
    assert low == pytest.approx(0.40, abs=0.02)
    assert high == pytest.approx(0.60, abs=0.02)
    assert interval(values) == (low, high)
    assert interval([]) == (0.0, 0.0)


def test_a_paired_interval_is_about_the_difference() -> None:
    assert paired_interval([0.1, 0.5, 0.9], [0.3, 0.7, 1.1]) == pytest.approx((0.2, 0.2))
    with pytest.raises(ValueError, match="shorter"):
        paired_interval([0.1, 0.5], [0.3])
