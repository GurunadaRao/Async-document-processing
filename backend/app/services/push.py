"""Use cases: register a browser for push, and send what is waiting."""

import logging
from collections.abc import Callable
from datetime import datetime

from app.domain.policy import User
from app.domain.push import BATCH, MAX_DEVICES, RETRY_AFTER, PendingPush
from app.services.ports import Pusher, PushStore

logger = logging.getLogger("vmax.push")


class Devices:
    def __init__(self, store: PushStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def register(self, user: User, token: str) -> None:
        await self._store.register(user.uid, token, self._clock(), MAX_DEVICES)

    async def remove(self, user: User, token: str) -> None:
        await self._store.remove(user.uid, token)

    async def remove_all(self, user: User) -> None:
        await self._store.remove_all(user.uid)


class SendPushes:
    def __init__(self, store: PushStore, pusher: Pusher, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._pusher = pusher
        self._clock = clock

    async def run_once(self) -> bool:
        """False if nothing was waiting."""
        now = self._clock()
        claimed = await self._store.claim(now, now + RETRY_AFTER, BATCH)
        for push in claimed:
            try:
                await self._send(push)
            except Exception:  # one failure must not hold back the rest; it is retried
                logger.exception("notification %s was not pushed", push.notification_id)
        return bool(claimed)

    async def _send(self, push: PendingPush) -> None:
        tokens = await self._store.tokens(push.uid)
        if tokens:
            result = await self._pusher.send(tokens, push.payload())
            for token in result.dead:
                await self._store.drop(token)
            if not result.delivered and len(result.dead) < len(tokens):
                return  # a device that may still work was missed
        await self._store.mark_pushed(push.notification_id, self._clock())
