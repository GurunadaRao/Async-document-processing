"""Turn a Firebase ID token into a `User`."""

import asyncio
import logging
from typing import Annotated, Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth as fb_auth

from app.firebase import firebase_app, is_configured
from app.policy import Role, User

logger = logging.getLogger(__name__)
_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(401, "invalid or missing token", {"WWW-Authenticate": "Bearer"})


def user_from_claims(claims: dict[str, Any]) -> User:
    try:
        role = Role(claims.get("role", Role.CITIZEN))
    except ValueError:
        role = Role.CITIZEN
    return User(
        uid=claims["uid"],
        email=claims.get("email"),
        role=role,
        department=claims.get("department"),
    )


async def require_user(
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if token is None:
        raise _unauthorized()
    if not is_configured():
        raise HTTPException(503, "Firebase is not configured on the server")
    try:
        claims = await asyncio.to_thread(
            fb_auth.verify_id_token, token.credentials, app=firebase_app(), check_revoked=True
        )
    except Exception as exc:
        logger.warning("token rejected: %s", exc)
        raise _unauthorized() from exc
    if not claims.get("email_verified"):
        raise HTTPException(403, "verify your email address first")
    return user_from_claims(claims)
