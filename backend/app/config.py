"""Settings, read from the environment and the repository root `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Not DATABASE_URL: an old `.env` may point that at a remote server.
    vmax_database_url: str = "postgresql+asyncpg://vmax:vmax@127.0.0.1:5433/vmax"

    firebase_project_id: str = ""
    firebase_credentials_path: str = ""
    firebase_credentials_json: str = ""
    google_application_credentials: str = ""
    firebase_web_api_key: str = ""
    firebase_auth_domain: str = ""
    firebase_app_id: str = ""
    firebase_messaging_sender_id: str = ""
    firebase_vapid_key: str = ""
    firebase_auth_emulator_host: str = ""
    auth_emulator_enabled: bool = False

    auth_rate_limit_per_minute: int = Field(default=120, ge=1)  # per signed-in user
    api_docs_enabled: bool = False
    cors_origins: str = (
        "https://frontend-ashy-three-96.vercel.app,"
        "https://async-document-processing-k1k2.onrender.com,"
        "http://localhost:3000,"
        "http://localhost:3003,"
        "http://127.0.0.1:3000,"
        "http://127.0.0.1:3003"
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    # Object storage, through the S3 API. The endpoint is left empty for AWS itself.
    s3_endpoint_url: str = ""
    s3_region: str = "auto"
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    totp_encryption_key: str = ""  # made by `python -m app.totp_key`

    gemini_api_key: str = ""
    gemini_draft_model: str = "gemini-3.5-flash"
    ai_enabled: bool = True
    # For a host with no free worker or scheduler (docs/design.md section 9).
    run_jobs_in_api: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
