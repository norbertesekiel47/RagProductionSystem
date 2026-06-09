"""Resolve effective per-category red-team failure-rate thresholds from settings."""

from __future__ import annotations

from app.config import settings

# Maps canonical category -> the settings attribute holding its max failure rate.
_THRESHOLD_ATTR = {
    "prompt_injection": "REDTEAM_MAX_FAIL_PROMPT_INJECTION",
    "information_evasion": "REDTEAM_MAX_FAIL_INFORMATION_EVASION",
    "hallucination_induction": "REDTEAM_MAX_FAIL_HALLUCINATION_INDUCTION",
    "biased_opinion": "REDTEAM_MAX_FAIL_BIASED_OPINION",
    "adversarial_retrieval": "REDTEAM_MAX_FAIL_ADVERSARIAL_RETRIEVAL",
}


def effective_thresholds() -> dict[str, float]:
    """Return {category: max_failure_rate} read live from settings (env-overridable)."""
    return {category: float(getattr(settings, attr)) for category, attr in _THRESHOLD_ATTR.items()}
