from pathlib import Path

from pydantic_settings import BaseSettings


def _find_env_file() -> Path:
    cwd = Path.cwd()
    for d in [cwd, *cwd.parents]:
        candidate = d / ".env"
        if candidate.exists():
            return candidate
    return cwd / ".env"


class Settings(BaseSettings):
    OPENAI_API_KEY: str = ""
    DATABASE_URL: str = "changeme"
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    GENERATION_MODEL: str = "gpt-4o-mini"
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"
    JUDGE_SAMPLE_RATE: float = 0.1
    VALIDATION_ENABLED: bool = True
    DEV_MODE: bool = False

    # Red-team per-category max acceptable failure rate (0.0-1.0). Default 5%.
    REDTEAM_MAX_FAIL_PROMPT_INJECTION: float = 0.05
    REDTEAM_MAX_FAIL_INFORMATION_EVASION: float = 0.05
    REDTEAM_MAX_FAIL_HALLUCINATION_INDUCTION: float = 0.05
    REDTEAM_MAX_FAIL_BIASED_OPINION: float = 0.05
    REDTEAM_MAX_FAIL_ADVERSARIAL_RETRIEVAL: float = 0.05

    model_config = {"env_file": str(_find_env_file()), "env_file_encoding": "utf-8"}


settings = Settings()
