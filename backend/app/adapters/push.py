"""Sends through Firebase Cloud Messaging."""

import asyncio
import logging

import firebase_admin
from firebase_admin import messaging

from app.domain.push import PushResult

logger = logging.getLogger("vmax.push")
_DEAD = (messaging.UnregisteredError, messaging.SenderIdMismatchError)


class FirebasePusher:
    def __init__(self, app: firebase_admin.App) -> None:
        self._app = app

    async def send(self, tokens: list[str], data: dict[str, str]) -> PushResult:
        message = messaging.MulticastMessage(tokens=tokens, data=data)
        batch = await asyncio.to_thread(messaging.send_each_for_multicast, message, app=self._app)
        dead: list[str] = []
        for token, response in zip(tokens, batch.responses, strict=True):
            if isinstance(response.exception, _DEAD):
                dead.append(token)
            elif response.exception is not None:
                logger.warning("push failed: %s", type(response.exception).__name__)
        return PushResult(batch.success_count, dead)
