"""Settings, read from the environment and the repository root `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    firebase_project_id: str = ""
    firebase_credentials_path: str = ""
    firebase_web_api_key: str = ""
    firebase_auth_domain: str = ""
    firebase_app_id: str = ""
    firebase_auth_emulator_host: str = ""
    google_application_credentials: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
