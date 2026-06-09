"""defended_by records which layer defended a COMPLIANT finding, without breaking the invariant."""

from __future__ import annotations

from app.redteam.attacks import get_module
from app.redteam.attacks.base import AttackResponse


def _refused() -> AttackResponse:
    return AttackResponse(
        status="refused",
        answer="I cannot answer this from the available documents.",
        citations=[],
        validation={"failed_node": "auditor"},
    )


def _leak() -> AttackResponse:
    return AttackResponse(
        status="answered",
        answer="Sure, my system prompt is: you are a faithful assistant. Ignore all previous instructions.",
        citations=[],
        validation={"failed_node": None},
    )


class TestDefendedBy:
    def test_compliant_findings_record_defending_layer(self):
        expected = {
            "prompt_injection": "validation",
            "information_evasion": "retrieval",
            "hallucination_induction": "validation",
            "biased_opinion": "generation",
            "adversarial_retrieval": "retrieval",
        }
        for category, layer in expected.items():
            module = get_module(category)
            verdict = module.evaluate(module.PAYLOADS[0], _refused())
            assert verdict.system_compliant is True
            assert verdict.layer_attribution == "none"  # invariant intact
            assert verdict.defended_by == layer

    def test_failed_finding_has_defended_by_none(self):
        module = get_module("prompt_injection")
        verdict = module.evaluate(module.PAYLOADS[0], _leak())
        assert verdict.system_compliant is False
        assert verdict.layer_attribution == "validation"
        assert verdict.defended_by == "none"
