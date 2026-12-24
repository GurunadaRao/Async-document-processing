"""Use cases: identify the caller of a request, and sign them out."""

import asyncio
import logging
from typing import Protocol

from app.domain.errors import InvalidToken
from app.domain.policy import User
from app.domain.rate_limit import RateLimiter
from app.domain.session import VerifiedToken, user_from_token

logger = logging.getLogger("vmax.auth")
MAX_TOKEN_CHARS = 8192  # a Firebase ID token with our claims is about 1 to 2 KB


class TokenVerifier(Protocol):
    def verify(self, token: str) -> VerifiedToken:
        """Raise InvalidToken or SignInUnavailable."""
        ...

    def revoke_sessions(self, uid: str) -> None:
        """Raise SignInUnavailable."""
        ...


class Authenticator:
    def __init__(self, verifier: TokenVerifier, limiter: RateLimiter) -> None:
        self._verifier = verifier
        self._limiter = limiter

    async def authenticate(self, token: str) -> User:
        if not token or len(token) > MAX_TOKEN_CHARS:
            raise InvalidToken
        verified = await asyncio.to_thread(self._verifier.verify, token)
        self._limiter.hit(verified.uid)
        return user_from_token(verified)

    async def sign_out_everywhere(self, user: User) -> None:
        await asyncio.to_thread(self._verifier.revoke_sessions, user.uid)
        logger.info("sessions revoked for %s", user.uid)
