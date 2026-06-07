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

    model_config = {"env_file": str(_find_env_file()), "env_file_encoding": "utf-8"}


settings = Settings()
