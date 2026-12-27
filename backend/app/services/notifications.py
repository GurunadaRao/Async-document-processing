"""Use cases: a user's own notifications. Everything is scoped by the caller's uid."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from app.domain.errors import NotificationNotFound
from app.domain.notifications import Notification
from app.domain.policy import User
from app.services.ports import NotificationStore


@dataclass(frozen=True)
class NotificationPage:
    items: list[Notification]
    next: int | None
    unread: int


class Notifications:
    def __init__(self, store: NotificationStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def list(self, user: User, *, before: int | None, limit: int) -> NotificationPage:
        rows = await self._store.list(user.uid, before, limit + 1)
        items = rows[:limit]
        more = len(rows) > limit
        unread = await self._store.unread(user.uid)
        return NotificationPage(items, items[-1].id if more else None, unread)

    async def mark_read(self, user: User, notification_id: int) -> None:
        """Someone else's notification is as absent as one that never existed."""
        if not await self._store.mark_read(user.uid, notification_id, self._clock()):
            raise NotificationNotFound
