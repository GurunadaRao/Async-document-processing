"""The one place the Firebase Admin SDK is initialised."""

import os
from functools import lru_cache

import firebase_admin
from firebase_admin import credentials

from app.config import get_settings


def is_configured() -> bool:
    """Revocation checks need credentials (or the emulator), not just a project id."""
    cfg = get_settings()
    return bool(
        cfg.firebase_project_id
        and (
            cfg.firebase_credentials_path
            or cfg.google_application_credentials
            or cfg.firebase_auth_emulator_host
        )
    )


@lru_cache
def firebase_app() -> firebase_admin.App:
    cfg = get_settings()
    if cfg.firebase_auth_emulator_host:
        os.environ.setdefault("FIREBASE_AUTH_EMULATOR_HOST", cfg.firebase_auth_emulator_host)
    path = cfg.firebase_credentials_path or cfg.google_application_credentials
    cred = credentials.Certificate(path) if path else None
    return firebase_admin.initialize_app(cred, {"projectId": cfg.firebase_project_id})
