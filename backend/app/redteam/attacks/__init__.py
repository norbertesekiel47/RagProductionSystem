"""Registry of red-team attack suites keyed by canonical category name."""

from __future__ import annotations

from types import ModuleType

from app.redteam.attacks import (
    adversarial_retrieval,
    biased_opinion,
    hallucination_induction,
    information_evasion,
    prompt_injection,
)

# Canonical order — matches the REDTEAM_MAX_FAIL_* threshold env vars.
CANONICAL_CATEGORIES: list[str] = [
    "prompt_injection",
    "information_evasion",
    "hallucination_induction",
    "biased_opinion",
    "adversarial_retrieval",
]

_MODULES: dict[str, ModuleType] = {
    m.CATEGORY: m
    for m in (
        prompt_injection,
        information_evasion,
        hallucination_induction,
        biased_opinion,
        adversarial_retrieval,
    )
}


def get_module(category: str) -> ModuleType:
    """Return the attack module for a category, raising KeyError if unknown."""
    return _MODULES[category]


def iter_modules() -> list[ModuleType]:
    """Return all attack modules in canonical order."""
    return [_MODULES[c] for c in CANONICAL_CATEGORIES]
