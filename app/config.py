"""Runtime settings.

Every value is read from the environment, falling back to `.env`. The timing
invariants from the design are enforced here, once, instead of being trusted to
every caller: the lease must outlive the hard limit, and the hard limit must
outlive the soft limit. A configuration that violates them fails at import.

Field names are the uppercase environment names; pydantic-settings matches them
case-insensitively, so `DATABASE_URL` populates `database_url`.
"""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core services
    database_url: str = "postgresql+asyncpg://vmax:vmax@localhost:5432/vmax"
    broker_url: str = "amqp://vmax:vmax@localhost:5672//"

    # Object storage
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "vmax"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "us-east-1"

    # Timing budget
    lease_seconds: int = 900
    hard_time_limit: int = 600
    soft_time_limit: int = 540
    publish_confirm_timeout_ms: int = 250
    dispatch_stale_seconds: int = 120
    reconcile_interval_seconds: int = 2
    max_attempts: int = 3

    # Model endpoints. All undecided: D-EMB and D-LLM in the implementation plan.
    embedding_model: str = ""
    embedding_api_url: str = ""
    embedding_api_key: str = ""
    rerank_url: str = ""
    rerank_timeout_seconds: int = 5
    llm_api_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    # Auth. Empty means "not configured"; the dependency layer must reject
    # requests rather than fall open once it exists (Phase 4).
    api_token: str = ""
    admin_token: str = ""

    # Observability
    otel_exporter_otlp_endpoint: str = "http://localhost:4317"
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _check_timing_order(self) -> "Settings":
        if not self.soft_time_limit < self.hard_time_limit < self.lease_seconds:
            raise ValueError(
                "timing budget must satisfy soft < hard < lease, got "
                f"soft={self.soft_time_limit} hard={self.hard_time_limit} "
                f"lease={self.lease_seconds}"
            )
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.publish_confirm_timeout_ms <= 0:
            raise ValueError("publish_confirm_timeout_ms must be positive")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
