"""Use cases: upload, list and retire official documents. The route has checked the policy."""

import builtins
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from app.domain.cases import Position
from app.domain.documents import (
    MAX_BYTES,
    MAX_NAME,
    Document,
    NewDocument,
    StoredPassage,
    clean_filename,
    content_type_of,
)
from app.domain.errors import (
    DocumentNotFound,
    DocumentState,
    InvalidFilename,
    UnsupportedType,
)
from app.domain.policy import User
from app.domain.uploads import staging_key
from app.services.ports import DocumentStore, ObjectStore
from app.services.uploads import read_staged


@dataclass(frozen=True)
class DocumentPage:
    items: list[Document]
    next: Position | None


class ManageDocuments:
    def __init__(
        self, store: DocumentStore, clock: Callable[[], datetime], storage: ObjectStore
    ) -> None:
        self._store = store
        self._clock = clock
        self._storage = storage

    async def upload(
        self, user: User, upload_id: UUID, filename: str, replaces_id: UUID | None
    ) -> Document:
        """Finishes a direct upload. A replaced document stays live until the worker has made
        the new one ready."""
        name = clean_filename(filename)
        if not 1 <= len(name) <= MAX_NAME:
            raise InvalidFilename
        content = await read_staged(self._storage, user.uid, upload_id, MAX_BYTES)
        content_type = content_type_of(content)
        if content_type is None:
            raise UnsupportedType
        # Written again under a name nobody was given an address for, so what was checked here
        # is what the worker reads.
        key = f"documents/{uuid4()}"
        await self._storage.put(key, content, content_type)
        digest = hashlib.sha256(content).hexdigest()
        new = NewDocument(name, content_type, digest, len(content), key, replaces_id)
        try:
            async with self._store.transaction() as repo:
                if replaces_id is not None and not await repo.lock_ready(replaces_id):
                    raise DocumentState
                now = self._clock()
                document = await repo.add(new, user.uid, now)
                await repo.add_event(document.id, user.uid, "uploaded", now)
        except Exception:
            await self._storage.delete(key)
            raise
        await self._storage.delete(staging_key(user.uid, upload_id))
        return document

    async def list(self, *, after: Position | None, limit: int) -> DocumentPage:
        async with self._store.transaction() as repo:
            rows = await repo.list(after, limit + 1)
        items = rows[:limit]
        more = len(rows) > limit
        return DocumentPage(items, Position(items[-1].created_at, items[-1].id) if more else None)

    async def preview(self, document_id: UUID) -> tuple[Document, builtins.list[StoredPassage]]:
        async with self._store.transaction() as repo:
            document = await repo.get(document_id)
            if document is None:
                raise DocumentNotFound
            return document, await repo.passages(document_id)

    async def retry(self, user: User, document_id: UUID) -> Document:
        async with self._store.transaction() as repo:
            now = self._clock()
            retried = await repo.retry(document_id, now)
            document = await repo.get(document_id)
            if document is None:
                raise DocumentNotFound
            if not retried:
                raise DocumentState
            await repo.add_event(document_id, user.uid, "retried", now)
            return document

    async def retire(self, user: User, document_id: UUID) -> Document:
        async with self._store.transaction() as repo:
            now = self._clock()
            retired = await repo.retire(document_id, now)
            document = await repo.get(document_id)
            if document is None:
                raise DocumentNotFound
            if not retired:
                raise DocumentState
            await repo.add_event(document_id, user.uid, "retired", now)
            return document
