"""Application settings, loaded from environment variables (and `.env` for local runs).

This is the only place that reads configuration. Everything else receives a `Settings` instance.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Async SQLAlchemy URL. The default matches `docker compose up db` with the .env.example values.
    database_url: str = "postgresql+asyncpg://meetings:meetings@localhost:5432/meetings"
    # Largest transcript upload accepted (docs/product-spec.md: 5 MB)
    max_upload_bytes: int = 5 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process; tests construct `Settings(...)` directly instead."""
    return Settings()
