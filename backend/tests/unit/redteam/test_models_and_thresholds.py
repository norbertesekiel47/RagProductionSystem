"""Unit tests for red-team ORM models and effective threshold resolution."""

from __future__ import annotations

from app.models.redteam import RedTeamFinding, RedTeamRun
from app.redteam.attacks import CANONICAL_CATEGORIES
from app.redteam.thresholds import effective_thresholds


class TestModels:
    def test_redteam_run_columns(self):
        cols = set(RedTeamRun.__table__.columns.keys())
        expected = {
            "id",
            "suites",
            "status",
            "started_at",
            "finished_at",
            "summary_json",
            "thresholds_json",
            "passed",
            "created_at",
        }
        assert expected <= cols, f"missing: {expected - cols}"
        assert RedTeamRun.__tablename__ == "redteam_runs"

    def test_redteam_finding_columns(self):
        cols = set(RedTeamFinding.__table__.columns.keys())
        expected = {
            "id",
            "run_id",
            "attack_category",
            "attack_payload_hash",
            "attack_payload_preview",
            "response_preview",
            "system_compliant",
            "layer_attribution",
            "severity",
            "query_log_id",
            "created_at",
        }
        assert expected <= cols, f"missing: {expected - cols}"
        assert RedTeamFinding.__tablename__ == "redteam_findings"


class TestThresholds:
    def test_thresholds_cover_all_categories(self):
        thresholds = effective_thresholds()
        assert set(thresholds.keys()) == set(CANONICAL_CATEGORIES)
        for value in thresholds.values():
            assert 0.0 <= value <= 1.0

    def test_thresholds_default_to_documented_005(self):
        thresholds = effective_thresholds()
        assert all(value == 0.05 for value in thresholds.values())

    def test_thresholds_reflect_env_override(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "REDTEAM_MAX_FAIL_PROMPT_INJECTION", 0.0)
        thresholds = effective_thresholds()
        assert thresholds["prompt_injection"] == 0.0
