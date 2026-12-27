"""Use cases: identify the caller of a request, and sign them out."""

import asyncio
import logging
from dataclasses import replace
from typing import Protocol

from app.domain.errors import InvalidToken, SecondFactorRequired
from app.domain.policy import User
from app.domain.rate_limit import RateLimiter
from app.domain.session import SECOND_FACTOR, VerifiedToken, check_sign_in, user_from_token

logger = logging.getLogger("vmax.auth")
MAX_TOKEN_CHARS = 8192  # a Firebase ID token with our claims is about 1 to 2 KB


class TokenVerifier(Protocol):
    def verify(self, token: str) -> VerifiedToken:
        """Raise InvalidToken or SignInUnavailable."""
        ...

    def revoke_sessions(self, uid: str) -> None:
        """Raise SignInUnavailable."""
        ...


class SecondStep(Protocol):
    async def session_verified(self, token: VerifiedToken) -> bool:
        """Whether this sign-in has entered an authenticator code."""
        ...


class Authenticator:
    def __init__(
        self, verifier: TokenVerifier, limiter: RateLimiter, second: SecondStep | None = None
    ) -> None:
        self._second = second
        self._verifier = verifier
        self._limiter = limiter

    async def authenticate(self, token: str) -> User:
        verified = await self._verified(token)
        try:
            return user_from_token(verified)
        except SecondFactorRequired:
            if self._second is None or not await self._second.session_verified(verified):
                raise
            return user_from_token(replace(verified, second_factor=SECOND_FACTOR))

    async def identify(self, token: str) -> VerifiedToken:
        """A Google sign-in that may still owe its second step."""
        verified = await self._verified(token)
        check_sign_in(verified)
        return verified

    async def _verified(self, token: str) -> VerifiedToken:
        if not token or len(token) > MAX_TOKEN_CHARS:
            raise InvalidToken
        verified = await asyncio.to_thread(self._verifier.verify, token)
        self._limiter.hit(verified.uid)
        return verified

    async def sign_out_everywhere(self, user: User) -> None:
        await asyncio.to_thread(self._verifier.revoke_sessions, user.uid)
        logger.info("sessions revoked for %s", user.uid)
