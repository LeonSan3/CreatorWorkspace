from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="", env_file=".env", extra="ignore"
    )

    data_dir: Path = Field(
        default=Path("data"),
        validation_alias=AliasChoices("CREATOR_WORKSPACE_DATA_DIR", "DATA_DIR"),
    )
    database_file: Path | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "CREATOR_WORKSPACE_DATABASE_PATH", "DATABASE_PATH"
        ),
    )
    database_sync_dir: Path | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "CREATOR_WORKSPACE_DATABASE_SYNC_DIR", "DATABASE_SYNC_DIR"
        ),
    )
    log_level: str = Field(
        default="INFO", validation_alias=AliasChoices("CREATOR_WORKSPACE_LOG_LEVEL", "LOG_LEVEL")
    )
    whisper_model_size: str = "small"
    whisper_device: str = "auto"
    whisper_compute_type: str = "auto"
    whisper_language: str | None = None
    summary_provider: str = "none"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash-lite"
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-5-mini"

    @property
    def database_path(self) -> Path:
        return self.database_file or self.data_dir / "database" / "creator_workspace.db"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "logs" / "creator_workspace.log"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
