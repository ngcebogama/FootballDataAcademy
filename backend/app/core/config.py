"""Application configuration.

Every value is environment-driven (`SFD_` prefix). See docs/04-security-and-configuration.md.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "dev-insecure-secret-change-me-in-production-0001"
DEFAULT_ADMIN_PASSWORD = "ChangeMe!2026"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SFD_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- application -----------------------------------------------------
    app_name: str = "SFD Football Data Academy API"
    environment: Literal["local", "test", "staging", "production"] = "local"
    api_v1_prefix: str = "/api/v1"
    api_version: str = "1.0.0"
    log_level: str = "INFO"

    # --- security --------------------------------------------------------
    secret_key: str = DEFAULT_SECRET_KEY
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "sfd-academy"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 14
    cors_origins: list[str] = ["http://localhost:5173"]
    bootstrap_admin_email: str = "admin@sfd.academy"
    bootstrap_admin_password: str = DEFAULT_ADMIN_PASSWORD
    bootstrap_admin_full_name: str = "SFD Administrator"
    seed_demo_data: bool = True

    # --- database --------------------------------------------------------
    database_url: str = "sqlite:///./sfd_academy.db"
    database_echo: bool = False

    # --- AI provider (OpenAI-compatible) ---------------------------------
    ai_base_url: str = "https://api.deepseek.com/v1"
    ai_api_key: str = ""
    ai_model: str = "deepseek-chat"
    ai_timeout_seconds: float = 60.0
    ai_temperature: float = 0.3
    ai_max_tokens: int = 900
    ai_max_context_chars: int = 12000
    ai_history_messages: int = 12
    ai_monthly_budget_usd: float = 25.0
    ai_user_requests_per_hour: int = 60
    ai_price_prompt_per_1m: float = 0.27
    ai_price_completion_per_1m: float = 1.10

    # --- sandbox ---------------------------------------------------------
    sandbox_python: str = ""
    sandbox_timeout_seconds: float = 5.0
    sandbox_memory_mb: int = 512
    sandbox_max_output_chars: int = 20000
    sandbox_max_source_chars: int = 20000
    sandbox_runs_per_minute: int = 20

    # --- object storage --------------------------------------------------
    storage_driver: Literal["local", "r2"] = "local"
    storage_local_root: str = "./var/storage"
    r2_endpoint_url: str = ""
    r2_bucket: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""

    # --- uploads ---------------------------------------------------------
    max_upload_mb: int = 25

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned.startswith("["):
                return value  # let pydantic parse JSON
            return [item.strip() for item in cleaned.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_test(self) -> bool:
        return self.environment == "test"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_api_key.strip())

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def validate_runtime(self) -> None:
        """Fail fast on unsafe production configuration."""
        if not self.is_production:
            return
        if self.secret_key == DEFAULT_SECRET_KEY or len(self.secret_key) < 32:
            raise RuntimeError(
                "SFD_SECRET_KEY must be set to a unique value of at least 32 characters in production."
            )
        if self.bootstrap_admin_password == DEFAULT_ADMIN_PASSWORD:
            raise RuntimeError(
                "SFD_BOOTSTRAP_ADMIN_PASSWORD must be changed from the default in production."
            )
        if "*" in self.cors_origins:
            raise RuntimeError("Wildcard CORS origins are not allowed in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
