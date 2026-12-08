"""Runtime configuration — environment only, never literals.

Reads from the process environment and an optional local ``.env`` (which is
gitignored). Nothing here has a credential default; absence of a credential
degrades the feature, it does not fall back to a hardcoded one.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Supabase (run state + job store)
    supabase_url: str = ""
    supabase_service_key: str = ""

    # Optional source credential
    apify_api_token: str = ""

    # Reserved for Stage 2+ (agentic action selection)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    default_source: str = "remoteok"
    default_limit: int = 25

    @property
    def supabase_enabled(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
