"""Use case: make one queued document searchable. The worker runs it in a loop."""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from app.domain.documents import Claim
from app.domain.errors import (
    ProviderBusy,
    ProviderFailed,
    StorageUnavailable,
    UnreadableDocument,
)
from app.domain.ingestion import MAX_PASSAGES, Passage, redact, split
from app.services.ports import Embedder, IngestionStore, ObjectStore, Parser

LEASE = timedelta(minutes=15)
BUSY_WAIT = timedelta(minutes=15)
RETRY_WAIT = timedelta(minutes=5)  # for each attempt made
BATCH = 20

logger = logging.getLogger("vmax.ingest")


class IngestDocument:
    def __init__(
        self,
        store: IngestionStore,
        parser: Parser,
        embedder: Embedder,
        clock: Callable[[], datetime],
        storage: ObjectStore,
    ) -> None:
        self._store = store
        self._parser = parser
        self._embedder = embedder
        self._clock = clock
        self._storage = storage

    async def run_once(self) -> bool:
        """False if nothing was waiting."""
        async with self._store.transaction() as repo:
            now = self._clock()
            await repo.fail_exhausted(now)
            claim = await repo.claim(now, now + LEASE)
        if claim is None:
            return False
        try:
            await self._ingest(claim)
        except (ProviderBusy, StorageUnavailable) as exc:
            now = self._clock()
            async with self._store.transaction() as repo:
                await repo.release(claim, now + BUSY_WAIT, now)
            logger.warning("document %s waits: %s", claim.document_id, exc.message)
        except (UnreadableDocument, ProviderFailed) as exc:
            await self._fail(claim, exc.message)
        except Exception:
            # Whatever went wrong, the admin sees a fixed message and the log has the detail.
            logger.exception("document %s failed", claim.document_id)
            await self._fail(claim, "something went wrong while reading the file")
        return True

    async def _fail(self, claim: Claim, message: str) -> None:
        now = self._clock()
        async with self._store.transaction() as repo:
            await repo.fail_attempt(claim, message, now + claim.attempt * RETRY_WAIT, now)

    async def _ingest(self, claim: Claim) -> None:
        async with self._store.transaction() as repo:
            key = await repo.storage_key(claim.document_id)
        content = await self._storage.get(key)
        pages = await self._parser.parse(content, claim.content_type)
        passages = [Passage(p.position, p.page, redact(p.text)) for p in split(pages)]
        if not passages:
            raise UnreadableDocument("no text found; scanned pages cannot be read")
        if len(passages) > MAX_PASSAGES:
            raise UnreadableDocument("the document has too much text")

        title = redact(claim.filename)
        vectors: list[list[float]] = []
        for start in range(0, len(passages), BATCH):
            async with self._store.transaction() as repo:
                if not await repo.renew(claim, self._clock() + LEASE):
                    return  # retired, or taken over by another worker
            texts = [p.text for p in passages[start : start + BATCH]]
            vectors += await self._embedder.embed_passages(title, texts)

        async with self._store.transaction() as repo:
            published = await repo.publish(
                claim, passages, vectors, self._embedder.model, self._clock()
            )
        logger.info("document %s %s", claim.document_id, "is live" if published else "was dropped")
