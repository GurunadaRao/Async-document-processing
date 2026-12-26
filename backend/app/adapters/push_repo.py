"""SQL for devices and the push queue. The conditions match `docs/db/queries.sql`."""

from datetime import datetime
from typing import Any

from sqlalchemy import CursorResult, text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.domain.errors import DatabaseUnavailable
from app.domain.push import ATTEMPTS, PendingPush


class SqlPushStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def _run(self, sql: str, params: dict[str, Any]) -> CursorResult[Any]:
        try:
            async with self._engine.begin() as conn:
                return await conn.execute(text(sql), params)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc

    async def register(self, uid: str, token: str, now: datetime, keep: int) -> None:
        """A browser that changes hands stops receiving the previous user's pushes."""
        await self._run(
            "INSERT INTO device_tokens (token, uid, last_seen_at) VALUES (:token, :uid, :now) "
            "ON CONFLICT (token) DO UPDATE SET uid = excluded.uid, "
            "last_seen_at = excluded.last_seen_at",
            {"token": token, "uid": uid, "now": now},
        )
        await self._run(
            "DELETE FROM device_tokens WHERE uid = :uid AND token NOT IN ("
            "SELECT token FROM device_tokens WHERE uid = :uid "
            "ORDER BY last_seen_at DESC, token LIMIT :keep)",
            {"uid": uid, "keep": keep},
        )

    async def remove(self, uid: str, token: str) -> None:
        await self._run(
            "DELETE FROM device_tokens WHERE token = :token AND uid = :uid",
            {"token": token, "uid": uid},
        )

    async def remove_all(self, uid: str) -> None:
        await self._run("DELETE FROM device_tokens WHERE uid = :uid", {"uid": uid})

    async def drop(self, token: str) -> None:
        await self._run("DELETE FROM device_tokens WHERE token = :token", {"token": token})

    async def tokens(self, uid: str) -> list[str]:
        found = await self._run("SELECT token FROM device_tokens WHERE uid = :uid", {"uid": uid})
        return [row[0] for row in found]

    async def claim(self, now: datetime, retry_at: datetime, limit: int) -> list[PendingPush]:
        """A crash after this leaves them to be retried at `retry_at`."""
        found = await self._run(
            "UPDATE notifications n SET push_attempts = n.push_attempts + 1, "
            "push_after = :retry FROM cases c WHERE c.id = n.case_id AND n.id IN ("
            "SELECT id FROM notifications WHERE pushed_at IS NULL AND push_attempts < :most "
            "AND push_after <= :now ORDER BY id FOR UPDATE SKIP LOCKED LIMIT :limit) "
            "RETURNING n.id AS notification_id, n.uid, n.case_id, c.tracking_id, n.kind",
            {"now": now, "retry": retry_at, "limit": limit, "most": ATTEMPTS},
        )
        return [PendingPush(**row) for row in found.mappings()]

    async def mark_pushed(self, notification_id: int, now: datetime) -> None:
        await self._run(
            "UPDATE notifications SET pushed_at = :now WHERE id = :id",
            {"id": notification_id, "now": now},
        )
