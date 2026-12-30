"""Every setting, with a default that works for local development."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # The owner creates tables. The app and the worker each connect as a role that owns nothing, and they need
    # only the address: postgresql://localhost:5434/handbook, without the owner's name and password, is enough.
    owner_database_url: str = "postgresql://rag:rag@localhost:5434/handbook"
    app_role_password: SecretStr = SecretStr("rag_app")
    worker_role_password: SecretStr = SecretStr("rag_worker")

    session_secret: SecretStr = SecretStr("local-development-only-change-me-please")
    session_hours: int = 8
    secure_cookies: bool = False

    openai_api_key: SecretStr = SecretStr("")
    answer_model: str = "gpt-6-luna"
    answer_effort: str = "low"
    verify_model: str = "gpt-6-luna"
    judge_model: str = "gpt-6.1-terra"
    embedding_model: str = "text-embedding-3-large"
    embedding_dimensions: int = 512

    # What one question may use before it has to stop.
    agent_max_steps: int = 6
    agent_max_tokens: int = 60_000
    agent_max_seconds: float = 60.0
    model_call_seconds: float = 25.0

    # What everyone together may spend in a day, and how often one caller may ask.
    daily_budget_usd: Decimal = Decimal("2.00")
    questions_per_minute: int = 6
    questions_per_day: int = 60
    # Every visitor can be any of the demo people. This turns off adding pages, and warns that questions are shared.
    public_demo: bool = False
    keep_runs_days: int = 30
    # Set this only when a proxy you control adds the caller's address to X-Forwarded-For.
    trust_forwarded_for: bool = False

    otlp_endpoint: str = ""
    log_level: str = "INFO"

    @property
    def live(self) -> bool:
        """False with no API key: only recorded answers and keyword search are available."""
        return bool(self.openai_api_key.get_secret_value().strip())

    def url_for(self, role: str, password: SecretStr) -> str:
        """The same address with another role's name and password."""
        scheme, rest = self.owner_database_url.split("://", 1)
        return f"{scheme}://{role}:{password.get_secret_value()}@{rest.rsplit('@', 1)[-1]}"

    @property
    def app_database_url(self) -> str:
        return self.url_for("rag_app", self.app_role_password)

    @property
    def worker_database_url(self) -> str:
        return self.url_for("rag_worker", self.worker_role_password)


settings = Settings()
