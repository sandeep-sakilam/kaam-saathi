"""Application settings, read from environment variables (and an optional .env file).

Every setting has a safe default so that a fresh clone with no configuration starts
in scripted demo mode with mock adapters.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", description="development, test or production")
    port: int = 8080
    log_level: str = "INFO"

    # Database: SQLite file by default; PostgreSQL / Cloud SQL via DATABASE_URL.
    database_url: str = "sqlite:///./data/kaam_saathi.db"
    seed_demo: bool = True

    # Gemini
    gemini_api_key: str = Field(default="", repr=False)

    @property
    def gemini_key_set(self) -> bool:
        key = self.gemini_api_key.strip()
        return bool(key) and not key.lower().startswith(("placeholder", "your-", "changeme"))

    @property
    def mode(self) -> str:
        """`live` when a Gemini key is configured, otherwise `scripted`."""
        return "live" if self.gemini_key_set else "scripted"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
