"""Application settings, loaded from environment variables or a .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEDGERLY_", env_file=".env", extra="ignore")

    app_name: str = "Ledgerly"
    environment: str = "development"
    debug: bool = False

    database_url: str = "sqlite+aiosqlite:///./ledgerly.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
