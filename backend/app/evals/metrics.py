"""Scores that need no model. Each one is small enough to check by hand, and the tests do."""

from __future__ import annotations

import math
import random
import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from statistics import mean

from app.evals.dataset import Need


def normal(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def covers(passage: str, quote: str) -> bool:
    """True when the passage holds the quote, or at least 60% of it in one unbroken run of words.

    Two systems cut pages in different places, so a quote may be split between two passages.
    """
    text, wanted = normal(passage), normal(quote)
    if wanted in text:
        return True
    words, target = text.split(), wanted.split()
    run = SequenceMatcher(None, words, target, autojunk=False).find_longest_match()
    return run.size >= 4 and run.size >= 0.6 * len(target)


Passage = tuple[str, str]  # (document id, text)


def met_at(needs: Sequence[Need], passages: Sequence[Passage]) -> list[int | None]:
    """For each need, the rank (from 1) of the first passage that covers it, or None."""
    found: list[int | None] = []
    for need in needs:
        rank = next(
            (
                n
                for n, (document, text) in enumerate(passages, start=1)
                if any(document == source.document_id and covers(text, source.quote) for source in need.any_of)
            ),
            None,
        )
        found.append(rank)
    return found


def recall(ranks: Sequence[int | None], k: int) -> float:
    """The share of needs met by the first k passages."""
    return sum(rank is not None and rank <= k for rank in ranks) / len(ranks)


def reciprocal_rank(ranks: Sequence[int | None]) -> float:
    best = min((rank for rank in ranks if rank is not None), default=None)
    return 1 / best if best else 0.0


def ndcg(ranks: Sequence[int | None], k: int) -> float:
    """Each need gives a gain of 1 at the rank where it is first met.

    The ideal puts every need at the top, whether or not search found it. Needs met by the same passage
    share that rank, and the ideal treats them the same way, so the score never passes 1.
    """
    gained = sum(1 / math.log2(rank + 1) for rank in ranks if rank is not None and rank <= k)
    places = sorted({rank for rank in ranks if rank is not None})
    groups = [sum(rank == place for rank in ranks) for place in places] + [1] * sum(rank is None for rank in ranks)
    ideal = sum(size / math.log2(n + 1) for n, size in enumerate(sorted(groups, reverse=True), start=1) if n <= k)
    return gained / ideal if ideal else 0.0


def facts_found(answer: str, facts: Sequence[Sequence[str]]) -> float:
    """The share of key facts whose text appears in the answer, in any accepted spelling."""
    text = normal(answer)
    return mean([any(normal(spelling) in text for spelling in fact) for fact in facts]) if facts else 1.0


def percentile(values: Sequence[float], share: float) -> float:
    """The smallest value that at least this share of the values do not exceed."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)] if ordered else 0.0


def interval(values: Sequence[float], rounds: int = 5_000, seed: int = 7) -> tuple[float, float]:
    """A 95% bootstrap interval for the mean."""
    if not values:
        return 0.0, 0.0
    rng = random.Random(seed)
    means = sorted(mean(rng.choices(values, k=len(values))) for _ in range(rounds))
    return means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]


def paired_interval(first: Sequence[float], second: Sequence[float]) -> tuple[float, float]:
    """A 95% interval for the mean of (second - first) over the same questions."""
    return interval([b - a for a, b in zip(first, second, strict=True)])
