"""Application settings, loaded from environment variables (and `.env` for local runs).

This is the only place that reads configuration. Everything else receives a `Settings` instance.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # `../.env` is the project-root .env when running from backend/; a later file wins.
    # In Docker, compose passes the variables in, so neither file is needed there.
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Async SQLAlchemy URL. The default matches `docker compose up db` with the .env.example values.
    database_url: str = "postgresql+asyncpg://meetings:meetings@localhost:5432/meetings"
    # Largest transcript upload accepted (docs/product-spec.md: 5 MB)
    max_upload_bytes: int = 5 * 1024 * 1024

    # Embeddings (ADR 0002). Changing the model means re-embedding every chunk.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    # bge recommends this instruction for short queries against longer passages; passages get none
    embedding_query_prefix: str = "Represent this sentence for searching relevant passages: "
    # Where the model files are downloaded to (None = fastembed's default cache folder)
    embedding_cache_dir: str | None = None

    # Language models: Gemini (free tier) first, local Ollama model as the fallback.
    # Without a Gemini key only the local model is used.
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    # A local model on CPU can take a while for a full answer
    llm_timeout_s: float = 120.0

    # Voice to transcript (ADR 0011): Gemini only, so it needs GEMINI_API_KEY.
    # A separate model setting, because free-tier quotas are counted per model.
    transcription_model: str = "gemini-3.5-flash"
    # Transcribing a long recording takes much longer than answering a question
    transcription_timeout_s: float = 300.0
    # Largest audio upload. The audio is sent inline in one request (ADR 0011): 15 MB is about
    # 15 minutes of 128 kbit/s MP3, or 30 minutes of a 64 kbit/s voice recording.
    max_audio_bytes: int = 15 * 1024 * 1024
    # Local fallback when Gemini can't transcribe: a faster-whisper model size ("base" ~145 MB).
    # It cannot tell voices apart. Empty = no fallback.
    whisper_model: str = "base"
    # Where the model files are (None = Hugging Face's default cache folder)
    whisper_cache_dir: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process; tests construct `Settings(...)` directly instead."""
    return Settings()
