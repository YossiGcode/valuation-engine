from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path


class Settings(BaseSettings):
    """
    Application configuration loaded from environment variables (.env file).
    """

    FMP_API_KEY: str | None = None
    FMP_BASE_URL: str = "https://financialmodelingprep.com/api/v3"
    EDGAR_BASE_URL: str = "https://data.sec.gov"
    CACHE_TTL_SECONDS: int = 86400
    LOG_LEVEL: str = "INFO"
    ENVIRONMENT: str = "development"
    ANTHROPIC_API_KEY: str | None = None
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    API_KEY_HEADER: str | None = None  # Optional: if set, all requests must include "X-API-Key: <value>"
    SEC_USER_AGENT: str = "valuation-engine research@example.com"  # SEC requires a real contact email; replace placeholder before production
    MAX_SENSITIVITY_CELLS: int = 400  # Cap on sensitivity grid cells (e.g., 20×20)

    _ROOT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
    # Prefer project-root .env for local dev; fall back to CWD .env if present.
    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",  # tolerate Telegram/Aider keys added by orchestrator deployment
    )


# Instantiate global settings object
settings = Settings()
