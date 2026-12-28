"""The only module that talks to the Firebase Admin SDK."""

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

import firebase_admin
from firebase_admin import auth as fb_auth
from firebase_admin import credentials

from app.config import Settings
from app.domain.errors import InvalidToken, SignInUnavailable
from app.domain.session import VerifiedToken

logger = logging.getLogger("vmax.auth")
APP_NAME = "vmax"
CLOCK_SKEW_SECONDS = 10  # a slightly slow server clock must not reject a fresh token

# The token itself is at fault. Anything else is a fault on our side.
BAD_TOKEN_ERRORS = (
    fb_auth.InvalidIdTokenError,  # includes expired and revoked
    fb_auth.UserDisabledError,
    fb_auth.UserNotFoundError,
    ValueError,
)


def check_emulator_setting(cfg: Settings) -> None:
    """Emulator tokens are unsigned, so refuse to start unless this is clearly a demo project."""
    host = cfg.firebase_auth_emulator_host or os.environ.get("FIREBASE_AUTH_EMULATOR_HOST")
    if host and not (cfg.auth_emulator_enabled and cfg.firebase_project_id.startswith("demo-")):
        raise RuntimeError("Auth emulator needs AUTH_EMULATOR_ENABLED=true and a demo- project id")


def is_configured(cfg: Settings) -> bool:
    """Revocation checks need credentials (or the emulator), not just a project id."""
    return bool(
        cfg.firebase_project_id
        and (
            cfg.firebase_credentials_path
            or cfg.firebase_credentials_json
            or cfg.google_application_credentials
            or cfg.firebase_auth_emulator_host
        )
    )


def firebase_app(cfg: Settings) -> firebase_admin.App:
    try:
        return firebase_admin.get_app(APP_NAME)
    except ValueError:
        pass
    check_emulator_setting(cfg)
    if cfg.firebase_auth_emulator_host:
        os.environ.setdefault("FIREBASE_AUTH_EMULATOR_HOST", cfg.firebase_auth_emulator_host)
    if cfg.firebase_credentials_json:
        cred: credentials.Base | None = credentials.Certificate(
            json.loads(cfg.firebase_credentials_json)
        )
    else:
        path = cfg.firebase_credentials_path or cfg.google_application_credentials
        cred = credentials.Certificate(path) if path else None
    options = {"projectId": cfg.firebase_project_id}
    return firebase_admin.initialize_app(cred, options, name=APP_NAME)


def _verified(claims: dict[str, Any]) -> VerifiedToken:
    sign_in = claims.get("firebase") or {}
    return VerifiedToken(
        uid=claims["uid"],
        email=claims.get("email"),
        email_verified=claims.get("email_verified") is True,
        provider=sign_in.get("sign_in_provider"),
        second_factor=sign_in.get("sign_in_second_factor"),
        signed_in_at=datetime.fromtimestamp(claims["auth_time"], UTC),
        role=claims.get("role"),
        department=claims.get("department"),
    )


class FirebaseTokenVerifier:
    def __init__(self, cfg: Settings) -> None:
        self._cfg = cfg

    def _app(self) -> firebase_admin.App:
        if not is_configured(self._cfg):
            raise SignInUnavailable
        try:
            return firebase_app(self._cfg)
        except Exception as exc:
            logger.exception("Firebase could not start")
            raise SignInUnavailable from exc

    def verify(self, token: str) -> VerifiedToken:
        app = self._app()
        try:
            claims = fb_auth.verify_id_token(
                token, app=app, check_revoked=True, clock_skew_seconds=CLOCK_SKEW_SECONDS
            )
            return _verified(claims)
        except BAD_TOKEN_ERRORS as exc:
            logger.info("token rejected: %s", type(exc).__name__)
            raise InvalidToken from exc
        except Exception as exc:
            logger.exception("token could not be checked")
            raise SignInUnavailable from exc

    def revoke_sessions(self, uid: str) -> None:
        app = self._app()
        try:
            fb_auth.revoke_refresh_tokens(uid, app=app)
        except Exception as exc:
            logger.exception("sessions could not be revoked")
            raise SignInUnavailable from exc


class FirebaseIdentity:
    """Accounts and role claims for `set_role`."""

    def __init__(self, cfg: Settings) -> None:
        self._app = firebase_app(cfg)

    def uid_for(self, email: str) -> str:
        try:
            return str(fb_auth.get_user_by_email(email, app=self._app).uid)
        except fb_auth.UserNotFoundError as exc:
            raise ValueError("no account with that email; they must sign in once first") from exc

    def ensure_login(self, email: str, password: str) -> None:
        """An email and password account with this password, marked as verified."""
        try:
            uid = fb_auth.get_user_by_email(email, app=self._app).uid
        except fb_auth.UserNotFoundError:
            fb_auth.create_user(email=email, password=password, email_verified=True, app=self._app)
            return
        fb_auth.update_user(uid, password=password, email_verified=True, app=self._app)

    def has_second_factor(self, uid: str) -> bool:
        # The Python SDK has no public accessor for enrolled factors.
        factors = fb_auth.get_user(uid, app=self._app)._data.get("mfaInfo") or []
        return any("totpInfo" in factor for factor in factors)

    def set_claims(self, uid: str, claims: dict[str, str]) -> None:
        fb_auth.set_custom_user_claims(uid, claims, app=self._app)
        fb_auth.revoke_refresh_tokens(uid, app=self._app)
