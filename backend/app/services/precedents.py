"""Use cases: an admin lists and retires precedents, and the worker indexes them."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.cases import Position
from app.domain.errors import InvalidState, PrecedentNotFound, ProviderBusy, ProviderFailed
from app.domain.ingestion import redact
from app.domain.policy import User
from app.domain.precedents import Precedent, PrecedentClaim
from app.services.ports import Embedder, PrecedentStore

LEASE = timedelta(minutes=15)
BUSY_WAIT = timedelta(minutes=15)
RETRY_WAIT = timedelta(minutes=5)  # for each attempt made

logger = logging.getLogger("vmax.precedents")


@dataclass(frozen=True)
class PrecedentPage:
    items: list[Precedent]
    next: Position | None


class ManagePrecedents:
    def __init__(self, store: PrecedentStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def list(self, after: Position | None, limit: int) -> PrecedentPage:
        async with self._store.transaction() as repo:
            found = await repo.list(after, limit + 1)
        items = found[:limit]
        more = len(found) > limit
        return PrecedentPage(items, Position(items[-1].created_at, items[-1].id) if more else None)

    async def retire(self, user: User, precedent_id: UUID) -> Precedent:
        async with self._store.transaction() as repo:
            if await repo.get(precedent_id) is None:
                raise PrecedentNotFound
            if not await repo.retire(precedent_id, user.uid, self._clock()):
                raise InvalidState
            done = await repo.get(precedent_id)
        assert done is not None
        return done


class IndexPrecedent:
    """Make one queued note searchable. A note is one passage."""

    def __init__(
        self, store: PrecedentStore, embedder: Embedder, clock: Callable[[], datetime]
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._clock = clock

    async def run_once(self) -> bool:
        """False if nothing was waiting."""
        async with self._store.transaction() as repo:
            now = self._clock()
            await repo.fail_exhausted(now)
            claim = await repo.claim(now, now + LEASE)
        if claim is None:
            return False
        try:
            await self._index(claim)
        except ProviderBusy:
            now = self._clock()
            async with self._store.transaction() as repo:
                await repo.release(claim, now + BUSY_WAIT, now)
            logger.warning("precedent %s waits: provider busy", claim.precedent_id)
        except ProviderFailed:
            await self._fail(claim)
        except Exception:
            logger.exception("precedent %s failed", claim.precedent_id)
            await self._fail(claim)
        return True

    async def _index(self, claim: PrecedentClaim) -> None:
        title = f"Precedent {claim.department}"
        vector = (await self._embedder.embed_passages(title, [redact(claim.note)]))[0]
        async with self._store.transaction() as repo:
            # Nothing is saved if it was retired meanwhile.
            ready = await repo.publish(claim, vector, self._embedder.model, self._clock())
        logger.info("precedent %s %s", claim.precedent_id, "is live" if ready else "was dropped")

    async def _fail(self, claim: PrecedentClaim) -> None:
        now = self._clock()
        async with self._store.transaction() as repo:
            await repo.fail_attempt(claim, now + claim.attempt * RETRY_WAIT, now)
