"""SQL for reading notifications. They are written by the case repository, with the change."""

from datetime import datetime
from typing import Any

from sqlalchemy import CursorResult, text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.domain.errors import DatabaseUnavailable
from app.domain.notifications import Notification


class SqlNotificationStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def _run(self, sql: str, params: dict[str, Any]) -> CursorResult[Any]:
        try:
            async with self._engine.begin() as conn:
                return await conn.execute(text(sql), params)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc

    async def list(self, uid: str, before: int | None, limit: int) -> list[Notification]:
        found = await self._run(
            "SELECT n.id, n.kind, n.case_id, c.tracking_id, n.created_at, n.read_at "
            "FROM notifications n JOIN cases c ON c.id = n.case_id "
            "WHERE n.uid = :uid AND (CAST(:before AS bigint) IS NULL OR n.id < :before) "
            "ORDER BY n.id DESC LIMIT :limit",
            {"uid": uid, "before": before, "limit": limit},
        )
        return [Notification(**row) for row in found.mappings()]

    async def unread(self, uid: str) -> int:
        found = await self._run(
            "SELECT count(*) FROM notifications WHERE uid = :uid AND read_at IS NULL", {"uid": uid}
        )
        return int(found.scalar_one())

    async def mark_read(self, uid: str, notification_id: int, now: datetime) -> bool:
        found = await self._run(
            "UPDATE notifications SET read_at = coalesce(read_at, :now) "
            "WHERE id = :id AND uid = :uid RETURNING id",
            {"id": notification_id, "uid": uid, "now": now},
        )
        return found.first() is not None
