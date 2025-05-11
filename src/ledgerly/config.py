"""Application settings, loaded from environment variables or a .env file."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEDGERLY_", env_file=".env", extra="ignore")

    app_name: str = "Ledgerly"
    environment: str = "development"
    debug: bool = False

    database_url: str = "sqlite+aiosqlite:///./ledgerly.db"

    secret_key: str = Field(default="change-me-in-production-please-32b", min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 14


@lru_cache
def get_settings() -> Settings:
    return Settings()
