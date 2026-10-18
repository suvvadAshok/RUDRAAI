from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = BACKEND_DIR.parent.parent
ENV_FILE = BACKEND_DIR / ".env"
ROOT_ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "RudraAI API"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    OLLAMA_HOST: str = "http://localhost:11434"

    OLLAMA_TEXT_MODEL: str = "qwen2.5:3b"
    OLLAMA_VISION_MODEL: str = "qwen2.5vl:3b"

    DATABASE_URL: str = "sqlite:///data/rudra.db"

    DEBUG: bool = False

    GMAIL_EMAIL: str | None = None
    GMAIL_APP_PASSWORD: str | None = None

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), str(ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()