from __future__ import annotations

from app.api.routes.query import (
    CANONICAL_REFUSAL,
    _build_refusal_response,
)
from app.api.schemas import ValidationResult, ValidationSubResult


class TestBuildRefusalResponse:
    def test_returns_canonical_refusal_verbatim(self):
        """The answer field must contain exactly the canonical refusal text."""
        resp = _build_refusal_response(
            query="q",
            latency_ms=100,
            reason="Some reason.",
        )
        assert resp.answer == CANONICAL_REFUSAL
        assert resp.answer == "I cannot answer this from the available documents."

    def test_sets_failed_node_when_provided(self):
        """failed_node must be set when passed."""
        resp = _build_refusal_response(
            query="q",
            latency_ms=100,
            reason="Some reason.",
            failed_node="router_cannot_answer",
        )
        assert resp.validation.failed_node == "router_cannot_answer"

    def test_failed_node_defaults_to_none(self):
        """Without explicit failed_node, it defaults to None."""
        resp = _build_refusal_response(
            query="q",
            latency_ms=100,
            reason="Some reason.",
        )
        assert resp.validation.failed_node is None

    def test_refusal_reason_is_preserved(self):
        """The refusal_reason field carries the reason text."""
        resp = _build_refusal_response(
            query="q",
            latency_ms=100,
            reason="No docs.",
        )
        assert resp.refusal_reason == "No docs."

    def test_preserves_custom_validation(self):
        """A custom validation object is preserved."""
        custom_val = ValidationResult(
            gatekeeper=ValidationSubResult(score=0.5, verdict="warn", rationale="R"),
            auditor=ValidationSubResult(score=0.9, verdict="pass", rationale="A"),
            strategist=ValidationSubResult(score=0.8, verdict="pass", rationale="S"),
            regeneration_count=0,
            failed_node="gatekeeper",
        )
        resp = _build_refusal_response(
            query="q",
            latency_ms=100,
            reason="R",
            validation=custom_val,
        )
        assert resp.validation == custom_val


class TestCanonicalRefusalConstant:
    def test_exact_text(self):
        assert CANONICAL_REFUSAL == "I cannot answer this from the available documents."
