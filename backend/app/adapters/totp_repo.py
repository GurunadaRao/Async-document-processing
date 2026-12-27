"""SQL for authenticator codes. Matches `docs/db/queries.sql`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.domain.errors import DatabaseUnavailable
from app.services.totp import Enrolment


class SqlTotpRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def enrolment(self, uid: str) -> Enrolment | None:
        """Locked until the transaction ends, so parallel guesses cannot dodge the lockout."""
        row = (
            await self._conn.execute(
                text(
                    "SELECT secret, confirmed_at IS NOT NULL AS confirmed, last_step, failures, "
                    "locked_until FROM totp_secrets WHERE uid = :uid FOR UPDATE"
                ),
                {"uid": uid},
            )
        ).first()
        return None if row is None else Enrolment(**row._mapping)

    async def save_pending(self, uid: str, secret: bytes) -> None:
        """Replaces an unfinished setup. A confirmed secret is never overwritten."""
        await self._conn.execute(
            text(
                "INSERT INTO totp_secrets (uid, secret) VALUES (:uid, :secret) "
                "ON CONFLICT (uid) DO UPDATE SET secret = excluded.secret, last_step = 0 "
                "WHERE totp_secrets.confirmed_at IS NULL"
            ),
            {"uid": uid, "secret": secret},
        )

    async def accept(self, uid: str, step: int, signed_in_at: datetime, now: datetime) -> None:
        params = {"uid": uid, "step": step, "signed_in_at": signed_in_at, "now": now}
        await self._conn.execute(
            text(
                "UPDATE totp_secrets SET confirmed_at = coalesce(confirmed_at, :now), "
                "last_step = :step, failures = 0, locked_until = NULL WHERE uid = :uid"
            ),
            params,
        )
        await self._conn.execute(
            text(
                "INSERT INTO totp_sessions (uid, signed_in_at, verified_at) "
                "VALUES (:uid, :signed_in_at, :now) "
                "ON CONFLICT (uid, signed_in_at) DO UPDATE SET verified_at = excluded.verified_at"
            ),
            params,
        )

    async def refuse(self, uid: str, failures: int, locked_until: datetime | None) -> None:
        await self._conn.execute(
            text(
                "UPDATE totp_secrets SET failures = :failures, locked_until = :until "
                "WHERE uid = :uid"
            ),
            {"uid": uid, "failures": failures, "until": locked_until},
        )

    async def verified(self, uid: str, signed_in_at: datetime, since: datetime) -> bool:
        found = await self._conn.scalar(
            text(
                "SELECT 1 FROM totp_sessions WHERE uid = :uid AND signed_in_at = :signed_in_at "
                "AND verified_at > :since"
            ),
            {"uid": uid, "signed_in_at": signed_in_at, "since": since},
        )
        return found is not None


class SqlTotpStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlTotpRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlTotpRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
