import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def disable_validation_for_integration_tests(monkeypatch):
    """Disable the LLM validation pipeline for non-M7 integration tests to keep test latency low."""
    monkeypatch.setattr(settings, "VALIDATION_ENABLED", False)
