"""Application settings, loaded from environment variables or a .env file."""

from functools import lru_cache
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "change-me-in-production-please-32b"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEDGERLY_", env_file=".env", extra="ignore")

    app_name: str = "Ledgerly"
    environment: str = "development"
    debug: bool = False

    database_url: str = "sqlite+aiosqlite:///./ledgerly.db"
    redis_url: str = "redis://localhost:6379/0"

    secret_key: str = Field(default=DEV_SECRET, min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 14

    base_currency: str = "USD"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 10

    # AI features are optional: without a key Ledgerly uses its rule-based fallbacks.
    ai_enabled: bool = False
    ai_model: str = "claude-opus-5-5"
    # Used only when the main model fails for a technical reason, never after a refusal.
    ai_fallback_model: str = "claude-sonnet-5-5"
    ai_timeout_seconds: float = 60.0

    budget_alert_thresholds: list[int] = [80, 100]
    anomaly_z_threshold: float = 3.5
    rate_limit_per_minute: int = 120

    # OpenTelemetry: an OTLP/HTTP collector URL turns tracing on (needs the otel extra).
    otel_endpoint: str = ""
    otel_service_name: str = "ledgerly"

    @model_validator(mode="after")
    def _require_real_secret(self) -> Self:
        if self.environment == "production" and self.secret_key == DEV_SECRET:
            raise ValueError("set LEDGERLY_SECRET_KEY to a long random value in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
