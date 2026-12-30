"""Arithmetic for the agent: right answers, and nothing but arithmetic."""

from __future__ import annotations

import pytest

from app.agent.calculator import ExpressionError, calculate, shown


@pytest.mark.parametrize(
    ("expression", "result"),
    [
        ("2 + 3 * 4", "14"),
        ("(2 + 3) * 4", "20"),
        ("10 - 4 - 3", "3"),
        ("-5 + 2", "-3"),
        ("$1,500 * 12", "18000"),
        ("5% * 200", "10"),
        ("200 + 12%", "200.12"),
        ("0.1 + 0.2", "0.3"),
        ("10 / 4", "2.5"),
        ("100 / 3", "33.33"),
        ("90 * 100", "9000"),
    ],
)
def test_works_out(expression: str, result: str) -> None:
    assert shown(calculate(expression)) == result


@pytest.mark.parametrize("expression", ["1 / 0", "0 / 0", "5 / (3 - 3)"])
def test_a_division_by_zero_is_an_error_the_model_can_read(expression: str) -> None:
    with pytest.raises(ExpressionError, match="no answer"):
        calculate(expression)


@pytest.mark.parametrize("expression", ["1e400", "1e300 * 1e300", "99999999999999999999 * 99999999999999999999"])
def test_a_number_too_big_to_show_is_an_error_too(expression: str) -> None:
    with pytest.raises(ExpressionError):
        shown(calculate(expression))


@pytest.mark.parametrize(
    "expression",
    [
        "9 ** 9 ** 9",
        "__import__('os').system('true')",
        "(1).__class__",
        "abs(1)",
        "x + 1",
        "'a' * 3",
        "[1][0]",
        "True + 1",
        "2j * 2",
        "",
        "   ",
        "1 +",
        "(" * 150 + "1" + ")" * 150,
    ],
)
def test_refuses_what_is_not_arithmetic(expression: str) -> None:
    with pytest.raises(ExpressionError):
        calculate(expression)
