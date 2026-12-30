"""Arithmetic for the agent. It parses the expression and walks the tree, so nothing is ever executed."""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable
from decimal import Decimal, DivisionByZero, InvalidOperation

_BINARY: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


class ExpressionError(ValueError):
    pass


def calculate(expression: str) -> Decimal:
    """Evaluate + - * / and brackets. Commas, currency signs and % are accepted: 5% means 0.05."""
    cleaned = re.sub(r"[$£€,\s]", "", expression)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", cleaned)
    if not cleaned or len(cleaned) > 200:
        raise ExpressionError("write a short expression such as (75 + 25) * 3")
    try:
        value = _walk(ast.parse(cleaned, mode="eval").body)
    except (SyntaxError, RecursionError) as error:
        raise ExpressionError("that is not arithmetic") from error
    except (DivisionByZero, InvalidOperation) as error:
        raise ExpressionError("that has no answer, such as a division by zero") from error
    if not value.is_finite() or value.adjusted() > 20:
        raise ExpressionError("that number is too big")
    return value


def _walk(node: ast.expr) -> Decimal:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_walk(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        return _BINARY[type(node.op)](_walk(node.left), _walk(node.right))
    raise ExpressionError("only numbers, brackets and + - * / are allowed")


def shown(value: Decimal) -> str:
    """At most two decimals, and no trailing zeros."""
    text = f"{value.quantize(Decimal('0.01')):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
