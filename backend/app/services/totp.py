"""Use cases: set up an authenticator app, and enter a code after signing in."""

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.domain import totp
from app.domain.errors import (
    AlreadyEnrolled,
    NotEnrolled,
    SecondFactorUnavailable,
    TooManyCodes,
    WrongCode,
)
from app.domain.session import VerifiedToken, require_recent_sign_in

logger = logging.getLogger("vmax.auth")


@dataclass(frozen=True)
class Enrolment:
    secret: bytes  # sealed
    confirmed: bool
    last_step: int
    failures: int
    locked_until: datetime | None


@dataclass(frozen=True)
class Setup:
    secret: str
    uri: str


class TotpRepository(Protocol):
    async def enrolment(self, uid: str) -> Enrolment | None: ...
    async def save_pending(self, uid: str, secret: bytes) -> None: ...
    async def accept(self, uid: str, step: int, signed_in_at: datetime, now: datetime) -> None: ...
    async def refuse(self, uid: str, failures: int, locked_until: datetime | None) -> None: ...
    async def verified(self, uid: str, signed_in_at: datetime, since: datetime) -> bool: ...


class TotpStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[TotpRepository]: ...


class Box(Protocol):
    def seal(self, secret: str, owner: str) -> bytes: ...
    def open(self, sealed: bytes, owner: str) -> str: ...


class Totp:
    def __init__(self, store: TotpStore, box: Box | None, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._box = box  # None until TOTP_ENCRYPTION_KEY is set
        self._clock = clock

    async def status(self, token: VerifiedToken) -> tuple[bool, bool]:
        """(an app is set up, this sign-in has entered a code)"""
        self._require_box()
        async with self._store.transaction() as repo:
            found = await repo.enrolment(token.uid)
        enrolled = found is not None and found.confirmed
        return enrolled, await self.session_verified(token)

    async def session_verified(self, token: VerifiedToken) -> bool:
        if self._box is None:
            return False
        since = self._clock() - totp.SESSION_LIFE
        async with self._store.transaction() as repo:
            return await repo.verified(token.uid, token.signed_in_at, since)

    async def setup(self, token: VerifiedToken) -> Setup:
        """A new secret, shown once. It counts only after `verify` proves the app has it."""
        box = self._require_box()
        require_recent_sign_in(token.signed_in_at, self._clock())
        secret = totp.new_secret()
        async with self._store.transaction() as repo:
            found = await repo.enrolment(token.uid)
            if found is not None and found.confirmed:
                raise AlreadyEnrolled
            await repo.save_pending(token.uid, box.seal(secret, token.uid))
        return Setup(secret, totp.setup_uri(secret, token.email or token.uid))

    async def verify(self, token: VerifiedToken, code: str) -> None:
        """Confirms a new setup, or passes the second step for this sign-in."""
        box = self._require_box()
        now = self._clock()
        # Raised after the transaction, so that a counted failure is kept.
        async with self._store.transaction() as repo:
            found = await repo.enrolment(token.uid)
            if found is None:
                raise NotEnrolled
            if found.locked_until is not None and found.locked_until > now:
                raise TooManyCodes(int((found.locked_until - now).total_seconds()) + 1)
            if not found.confirmed:
                require_recent_sign_in(token.signed_in_at, now)
            secret = box.open(found.secret, token.uid)
            step = totp.matching_step(secret, code, now, found.last_step)
            if step is None:
                failures = found.failures + 1
                locked = failures >= totp.MAX_FAILURES
                until = now + totp.LOCKOUT if locked else None
                await repo.refuse(token.uid, 0 if locked else failures, until)
            else:
                await repo.accept(token.uid, step, token.signed_in_at, now)
        if step is None:
            logger.info("wrong authenticator code from %s", token.uid)
            raise WrongCode

    def _require_box(self) -> Box:
        if self._box is None:
            raise SecondFactorUnavailable
        return self._box
