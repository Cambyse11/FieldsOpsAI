"""Centralized, validated application settings.

All configuration comes from environment variables (optionally a local `.env` file).
The application refuses to start with insecure defaults outside development.
"""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEV_SECRET = "dev-only-insecure-secret-change-me"  # noqa: S105 - explicit dev placeholder


class EmbeddingProvider(StrEnum):
    LOCAL = "local"  # FastEmbed ONNX models on CPU (default, no API key)
    HASH = "hash"  # deterministic, dependency-free; tests and offline smoke runs only


class LLMProvider(StrEnum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    MISTRAL = "mistral"
    FAKE = "fake"


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    # Repository-root .env first, then backend/.env (later files override earlier ones).
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # `KEY=` in .env means "use the default"
        extra="ignore",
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

    # Retrieval (ADR-0007). Changing the embedding model or dimension needs a re-embedding
    # job; the dimension is part of the database schema.
    embedding_provider: EmbeddingProvider = EmbeddingProvider.LOCAL
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_enabled: bool = True
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: str | None = None  # FastEmbed default cache when unset
    # Pre-downloaded model folders (offline or filtered networks): when set, no download.
    embedding_model_path: str | None = None
    reranker_model_path: str | None = None
    # CPU inference: threads per model session (empty = every core) and model calls that
    # may run at the same time. Tuned with the load test (docs/deployment.md).
    inference_threads: int | None = Field(default=None, ge=1, le=64)
    inference_concurrency: int = Field(default=2, ge=1, le=16)
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)

    # LLM (ADR-0004). Model IDs are configuration, never code. `fake` = deterministic,
    # offline, rule-based client for tests and key-less demos (labelled as such in reports).
    llm_provider: LLMProvider = LLMProvider.FAKE
    llm_model: str = ""
    llm_fast_model: str = ""
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    mistral_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=60, ge=5, le=300)
    llm_max_output_tokens: int = Field(default=2048, ge=256, le=16_000)
    # Cost estimates only when prices are configured (USD per million tokens, per role).
    llm_price_input_per_mtok: float | None = Field(default=None, ge=0)
    llm_price_output_per_mtok: float | None = Field(default=None, ge=0)
    llm_fast_price_input_per_mtok: float | None = Field(default=None, ge=0)
    llm_fast_price_output_per_mtok: float | None = Field(default=None, ge=0)

    # Agent budgets and approvals (docs/security.md §6-7).
    agent_max_analysis_rounds: int = Field(default=3, ge=1, le=5)
    agent_max_tool_calls: int = Field(default=12, ge=3, le=30)
    intervention_expiry_hours: int = Field(default=24, ge=1, le=168)
    agent_runs_per_minute: int = Field(default=10, ge=1, le=120)

    # MCP server (docs/architecture.md §8).
    mcp_calls_per_minute: int = Field(default=60, ge=1, le=600)

    # Tracing (ADR-0008): off unless an OTLP endpoint or Langfuse keys are set.
    otel_service_name: str = "fieldops-backend"
    otel_exporter_otlp_endpoint: str | None = None  # base URL, e.g. http://127.0.0.1:4318
    langfuse_host: str | None = None  # e.g. https://cloud.langfuse.com
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    # Prompts, evidence and model outputs are only exported when explicitly enabled.
    otel_capture_content: bool = False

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
