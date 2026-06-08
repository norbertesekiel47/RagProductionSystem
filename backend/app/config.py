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

    model_config = {"env_file": str(_find_env_file()), "env_file_encoding": "utf-8"}


settings = Settings()
