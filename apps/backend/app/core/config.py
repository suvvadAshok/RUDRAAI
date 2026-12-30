from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = BACKEND_DIR.parent.parent
ROOT_ENV_FILE = ROOT_DIR / ".env"
ENV_FILE = ROOT_ENV_FILE


class Settings(BaseSettings):
    APP_NAME: str = "RudraAI API"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    OLLAMA_HOST: str = "http://localhost:11434"

    OLLAMA_TEXT_MODEL: str = "qwen2.5:3b"
    OLLAMA_VISION_MODEL: str = "qwen2.5vl:3b"
    OLLAMA_NUM_CTX: int = 4096
    OLLAMA_LARGE_NUM_CTX: int = 8192
    OLLAMA_VISION_NUM_CTX: int = 4096
    OLLAMA_NUM_THREAD: int = 4
    OLLAMA_TIMEOUT_SECONDS: float = 120.0
    OLLAMA_VISION_TIMEOUT_SECONDS: float = 300.0
    OLLAMA_TEXT_KEEP_ALIVE: str = "5m"
    OLLAMA_VISION_KEEP_ALIVE: str = "45s"

    DATABASE_URL: str = "sqlite:///data/rudra.db"

    DEBUG: bool = False

    GMAIL_EMAIL: str | None = None
    GMAIL_APP_PASSWORD: str | None = None

    ENABLE_TELEGRAM: bool = False
    TELEGRAM_BOT_TOKEN: str | None = None
    TELEGRAM_ALLOWED_CHAT_ID: str | None = None

    LAPTOP_BRIDGE_SECRET: str | None = None
    HF_SPACE_URL: str = "https://suvvada1403-rudra-ai.hf.space"

    # Central Security & Safety Policy (Phase 0 / Tickets 04-06)
    RUDRA_API_TOKEN: str | None = None
    RUDRA_REQUIRE_AUTH: bool = True
    RUDRA_APPROVED_ROOTS: str = ""
    RUDRA_ALLOW_ARBITRARY_SHELL: bool = False
    RUDRA_ALLOW_LIVE_TRADING: bool = False
    RUDRA_ALLOW_DEVPILOT_MUTATIONS: bool = False
    RUDRA_BRIDGE_SIGNATURE_TTL_SECONDS: int = 120

    # Phase 4 Computer-Use Feature Flags (disabled by default per Blueprint Section 13)
    COMPUTER_USE_ENABLED: bool = False
    COMPUTER_USE_ALLOW_DRIVE: bool = False
    RUDRA_APPROVED_PROJECTS: str = ""

    # Phase 7 Model Intelligence Platform (local-first; cloud strictly opt-in)
    CLOUD_LLM_ENABLED: bool = False
    CLOUD_LLM_BASE_URL: str = ""
    CLOUD_LLM_MODEL: str = ""
    CLOUD_LLM_API_KEY: str | None = None
    RUDRA_AVAILABLE_RAM_GB: float = 8.0

    # Phase 8 Scoped MCP & Integrations (default-off MCP; per-integration kill switches)
    MCP_SERVER_ENABLED: bool = False
    MCP_MAX_RISK_TIER: str = "R1"
    MCP_RATE_LIMIT_PER_MINUTE: int = 30
    INTEGRATION_GMAIL_ENABLED: bool = True
    INTEGRATION_ORGANIZER_ENABLED: bool = True

    # Phase 9 Proactive Intelligence (opt-in by default, quiet-hours-aware, anti-spam)
    PROACTIVE_ENABLED: bool = False
    PROACTIVE_QUIET_START: str = "22:00"
    PROACTIVE_QUIET_END: str = "07:00"
    PROACTIVE_COOLDOWN_MINUTES: int = 120
    PROACTIVE_MAX_DAILY_NUDGES: int = 5

    # Phase 10 Isolated Specialist Modules (strictly disabled by default)
    SPECIALIST_INDIA_PAPER_TRADING_ENABLED: bool = False
    SPECIALIST_CONTENT_STUDIO_ENABLED: bool = False
    PAPER_TRADING_INITIAL_CASH_INR: float = 500000.0
    PAPER_TRADING_MAX_ORDER_PCT: float = 20.0
    PAPER_TRADING_MIN_CASH_BUFFER_PCT: float = 10.0

    AUTOMATE_SECRET: str | None = None
    AUTOMATE_TO_EMAIL: str | None = "suvvada03@gmail.com"

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
