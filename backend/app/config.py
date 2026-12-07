"""Backend runtime configuration with fail-closed production guards."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["local", "test", "staging", "production"]
StorageBackend = Literal["memory", "supabase"]

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: AppEnv = "production"
    storage_backend: StorageBackend = "supabase"
    allow_local_dev_auth: bool = False
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    sse_keepalive_seconds: float = Field(default=15.0, gt=0.0)
    max_event_buffer_size: int = Field(default=256, ge=1)
    max_message_length: int = Field(default=2000, ge=1)
    synthetic_step_delay_seconds: float = Field(default=0.0, ge=0.0)

    supabase_url: str | None = None
    supabase_secret_key: SecretStr | None = None
    google_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None

    groq_model: str = "openai/gpt-oss-120b"
    gemini_model: str = "gemini-3.5-flash-lite"
    ai_timeout_seconds: float = Field(default=30.0, gt=0.0)
    tavily_timeout_seconds: float = Field(default=15.0, gt=0.0)
    tavily_max_results: int = Field(default=5, ge=1, le=10)
    max_specialist_retries: int = Field(default=2, ge=0, le=5)
    orchestration_step_timeout_seconds: float = Field(default=45.0, gt=0.0)
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = Field(default=120, ge=5, le=5000)
    rate_limit_ai_requests_per_minute: int = Field(default=30, ge=2, le=1000)
    max_request_body_bytes: int = Field(default=65536, ge=1024, le=1048576)
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: str = "mailto:notifications@moki.app"

    # Optional Gmail read-only OAuth configuration (separate from Supabase user login)
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    google_gmail_redirect_uri: str | None = None
    gmail_oauth_scopes: str = "https://www.googleapis.com/auth/gmail.readonly"

    # Optional Redis URL for shared multi-instance rate limiting & transient state
    redis_url: str | None = None

    @model_validator(mode="after")
    def validate_safety_guards(self) -> "Settings":
        """Prevent local-only shortcuts and in-memory persistence outside local/test."""
        if self.app_env not in ("local", "test"):
            if self.allow_local_dev_auth:
                raise ValueError(
                    "allow_local_dev_auth is only permitted when app_env is 'local' or 'test'."
                )
            if self.storage_backend == "memory":
                raise ValueError(
                    "In-memory storage cannot be used outside 'local' or 'test' environments."
                )
        if any(origin.strip() == "*" for origin in self.cors_origins):
            raise ValueError("Wildcard CORS origin '*' is not permitted.")
        if self.supabase_secret_key is not None:
            secret_val = self.supabase_secret_key.get_secret_value().strip()
            if secret_val.startswith("sb_publishable_"):
                raise ValueError(
                    "SUPABASE_SECRET_KEY cannot be a publishable key (sb_publishable_...). "
                    "Use your Supabase Secret key (sb_secret_... or service_role JWT) from Supabase Settings -> API."
                )
        return self
