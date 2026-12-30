"""US dollars per million tokens, standard tier, read from the OpenAI pricing page on 2026-12-29."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    input: Decimal
    cached: Decimal
    output: Decimal


def _price(new: str, cached: str, output: str) -> Price:
    return Price(Decimal(new), Decimal(cached), Decimal(output))


PRICES: dict[str, Price] = {
    "gpt-4o-mini": _price("0.15", "0.075", "0.60"),
    "gpt-5.6-luna": _price("0.20", "0.02", "1.20"),
    "gpt-6-luna": _price("0.10", "0.01", "0.50"),
    "gpt-6.1-terra": _price("1.00", "0.05", "5.00"),
    "gpt-6.2-sol": _price("2.00", "0.10", "10.00"),
    "text-embedding-3-small": _price("0.02", "0.02", "0"),
    "text-embedding-3-large": _price("0.13", "0.13", "0"),
}


@dataclass(frozen=True)
class Usage:
    """Tokens and cost of one or more calls. `input_tokens` includes the cached ones."""

    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.cached_tokens + other.cached_tokens,
            self.output_tokens + other.output_tokens,
            self.cost_usd + other.cost_usd,
        )

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


def usage(model: str, input_tokens: int, cached_tokens: int, output_tokens: int) -> Usage:
    """Price a call. An unknown model raises: a missing price must never count as free."""
    price = PRICES[model]
    fresh = input_tokens - cached_tokens
    cost = (fresh * price.input + cached_tokens * price.cached + output_tokens * price.output) / _MILLION
    return Usage(input_tokens, cached_tokens, output_tokens, cost)
