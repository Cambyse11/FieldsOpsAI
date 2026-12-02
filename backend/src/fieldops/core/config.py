"""Centralized, validated application settings.

All configuration comes from environment variables (optionally a local `.env` file).
The application refuses to start with insecure defaults outside development.
"""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEV_SECRET = "dev-only-insecure-secret-change-me"  # noqa: S105 - explicit dev placeholder


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    # Repository-root .env first, then backend/.env (later files override earlier ones).
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "FieldOps AI"
    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    log_json: bool = Field(default=False, description="JSON logs; forced on outside development.")

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://fieldops:fieldops@127.0.0.1:5432/fieldops"
    )
    database_echo: bool = False
    cookie_secure: bool = True  # set False only for plain-http local development

    jwt_secret: SecretStr = SecretStr(_INSECURE_DEV_SECRET)
    jwt_issuer: str = "fieldops-ai"
    jwt_audience: str = "fieldops-api"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=30)

    @model_validator(mode="after")
    def _reject_insecure_defaults(self) -> Settings:
        if self.environment is not Environment.DEVELOPMENT:
            secret = self.jwt_secret.get_secret_value()
            is_placeholder = secret == _INSECURE_DEV_SECRET or secret.startswith("change-me")
            if is_placeholder or len(secret) < 32:
                raise ValueError(
                    "JWT_SECRET must be set to a random value of at least 32 characters "
                    "outside development."
                )
            self.log_json = True
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
