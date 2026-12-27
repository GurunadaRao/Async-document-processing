"""Authenticator codes. The rules run against an in-memory store; one test uses PostgreSQL."""

import asyncio
import base64
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.adapters.secret_box import SecretBox, new_key
from app.adapters.totp_repo import SqlTotpStore
from app.domain import totp
from app.domain.errors import (
    AlreadyEnrolled,
    SecondFactorRequired,
    SignInTooOld,
    TooManyCodes,
    WrongCode,
)
from app.domain.rate_limit import RateLimiter
from app.domain.session import VerifiedToken
from app.services.authentication import Authenticator
from app.services.totp import Enrolment, Totp

URL = os.environ.get("TEST_DATABASE_URL", "")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class MemoryStore:
    def __init__(self) -> None:
        self.secrets: dict[str, Enrolment] = {}
        self.sessions: dict[tuple[str, datetime], datetime] = {}

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator["MemoryStore"]:
        yield self

    async def enrolment(self, uid: str) -> Enrolment | None:
        return self.secrets.get(uid)

    async def save_pending(self, uid: str, secret: bytes) -> None:
        self.secrets[uid] = Enrolment(secret, False, 0, 0, None)

    async def accept(self, uid: str, step: int, signed_in_at: datetime, now: datetime) -> None:
        self.secrets[uid] = Enrolment(self.secrets[uid].secret, True, step, 0, None)
        self.sessions[uid, signed_in_at] = now

    async def refuse(self, uid: str, failures: int, locked_until: datetime | None) -> None:
        self.secrets[uid] = replace(self.secrets[uid], failures=failures, locked_until=locked_until)

    async def verified(self, uid: str, signed_in_at: datetime, since: datetime) -> bool:
        at = self.sessions.get((uid, signed_in_at))
        return at is not None and at > since


def signed_in(clock: Clock, **changes: object) -> VerifiedToken:
    token = VerifiedToken(
        uid="chief",
        email="chief@example.com",
        email_verified=True,
        provider="google.com",
        second_factor=None,
        signed_in_at=clock.now,
        role="commissioner",
    )
    return replace(token, **changes)


def code(secret: str, clock: Clock) -> str:
    return totp.code_at(secret, int(clock.now.timestamp()) // totp.STEP_SECONDS)


def wrong(secret: str, clock: Clock) -> str:
    step = int(clock.now.timestamp()) // totp.STEP_SECONDS
    near = {totp.code_at(secret, step + n) for n in (-1, 0, 1)}
    return next(c for c in ("000000", "000001", "000002", "000003") if c not in near)


def test_the_published_examples() -> None:
    secret = base64.b32encode(b"12345678901234567890").decode()
    for seconds, expected in ((59, "287082"), (1111111109, "081804"), (2000000000, "279037")):
        assert totp.code_at(secret, seconds // 30) == expected


def test_a_sealed_secret_opens_only_for_its_owner() -> None:
    box = SecretBox(new_key())
    sealed = box.seal("SECRET", "chief")
    assert b"SECRET" not in sealed and box.open(sealed, "chief") == "SECRET"
    with pytest.raises(Exception):  # noqa: B017
        box.open(sealed, "someone-else")


@pytest.mark.anyio
async def test_set_up_then_enter_a_code_each_sign_in() -> None:
    clock, store = Clock(), MemoryStore()
    service = Totp(store, SecretBox(new_key()), clock)

    class Verifier:
        token = signed_in(clock)

        def verify(self, _: str) -> VerifiedToken:
            return self.token

        def revoke_sessions(self, uid: str) -> None:
            pass

    verifier = Verifier()
    authenticator = Authenticator(verifier, RateLimiter(100, clock), service)
    with pytest.raises(SecondFactorRequired):
        await authenticator.authenticate("t")

    secret = (await service.setup(verifier.token)).secret
    used = code(secret, clock)
    await service.verify(verifier.token, used)
    assert (await authenticator.authenticate("t")).uid == "chief"
    with pytest.raises(AlreadyEnrolled):
        await service.setup(verifier.token)

    # Another sign-in owes its own code, and the one already used does not work again.
    clock.now += timedelta(seconds=1)
    verifier.token = signed_in(clock)
    with pytest.raises(SecondFactorRequired):
        await authenticator.authenticate("t")
    with pytest.raises(WrongCode):
        await service.verify(verifier.token, used)
    clock.now += timedelta(seconds=60)
    await service.verify(verifier.token, code(secret, clock))
    assert (await authenticator.authenticate("t")).uid == "chief"

    clock.now += totp.SESSION_LIFE
    with pytest.raises(SecondFactorRequired):
        await authenticator.authenticate("t")


@pytest.mark.anyio
async def test_five_wrong_codes_lock_and_an_old_sign_in_cannot_enrol() -> None:
    clock = Clock()
    service = Totp(MemoryStore(), SecretBox(new_key()), clock)
    token = signed_in(clock)
    secret = (await service.setup(token)).secret
    for _ in range(totp.MAX_FAILURES):
        with pytest.raises(WrongCode):
            await service.verify(token, wrong(secret, clock))
    with pytest.raises(TooManyCodes):
        await service.verify(token, code(secret, clock))
    clock.now += totp.LOCKOUT
    await service.verify(token, code(secret, clock))

    with pytest.raises(SignInTooOld):
        old = signed_in(clock, uid="late", signed_in_at=clock.now - timedelta(hours=2))
        await service.setup(old)


@pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
def test_the_database_keeps_the_count_and_the_session() -> None:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", URL)
    command.upgrade(config, "head")

    async def run() -> None:
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            await conn.execute(text("TRUNCATE totp_secrets CASCADE"))
        clock = Clock()
        service = Totp(SqlTotpStore(engine), SecretBox(new_key()), clock)
        token = signed_in(clock)
        secret = (await service.setup(token)).secret
        with pytest.raises(WrongCode):
            await service.verify(token, wrong(secret, clock))
        async with SqlTotpStore(engine).transaction() as repo:
            found = await repo.enrolment(token.uid)
        assert found is not None and found.failures == 1 and not found.confirmed
        await service.verify(token, code(secret, clock))
        assert await service.status(token) == (True, True)
        await engine.dispose()

    asyncio.run(run())
