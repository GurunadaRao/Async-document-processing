"""SQL for documents. The conditions match `docs/db/queries.sql`."""

import builtins
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.domain.cases import Position
from app.domain.documents import (
    Document,
    DocumentStatus,
    FoundPassage,
    NewDocument,
    StoredPassage,
)
from app.domain.errors import DatabaseUnavailable, DuplicateDocument

_COLUMNS = "id, filename, status, attempts, error, size_bytes, replaces_id, created_at"
_LIVE_INDEXES = ("documents_one_live_copy", "documents_one_replacement")


def _document(row: Mapping[str, Any]) -> Document:
    values: dict[str, Any] = dict(row)
    values["status"] = DocumentStatus(values["status"])
    return Document(**values)


class SqlDocumentRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def _all(self, sql: str, params: dict[str, Any]) -> list[Mapping[str, Any]]:
        result = await self._conn.execute(text(sql), params)
        return [dict(row) for row in result.mappings()]

    async def lock_ready(self, document_id: UUID) -> bool:
        found = await self._all(
            "SELECT id FROM documents WHERE id = :id AND status = 'ready' FOR SHARE",
            {"id": document_id},
        )
        return bool(found)

    async def add(self, new: NewDocument, uid: str, now: datetime) -> Document:
        try:
            found = await self._all(
                "INSERT INTO documents (filename, content_type, sha256, size_bytes, replaces_id, "
                "uploaded_by, retry_after, created_at, updated_at) VALUES (:filename, :type, "
                ":sha256, :size, :replaces, :uid, :now, :now, :now) "
                f"RETURNING {_COLUMNS}",
                {
                    "filename": new.filename,
                    "type": new.content_type,
                    "sha256": new.sha256,
                    "size": len(new.content),
                    "replaces": new.replaces_id,
                    "uid": uid,
                    "now": now,
                },
            )
        except IntegrityError as exc:
            if any(name in str(exc.orig) for name in _LIVE_INDEXES):
                raise DuplicateDocument from exc
            raise
        document = _document(found[0])
        await self._conn.execute(
            text("INSERT INTO document_files (document_id, content) VALUES (:id, :content)"),
            {"id": document.id, "content": new.content},
        )
        return document

    async def get(self, document_id: UUID) -> Document | None:
        found = await self._all(
            f"SELECT {_COLUMNS} FROM documents WHERE id = :id", {"id": document_id}
        )
        return _document(found[0]) if found else None

    async def list(self, after: Position | None, limit: int) -> list[Document]:
        where = "WHERE (created_at, id) < (:at, :id) " if after else ""
        params: dict[str, Any] = {"limit": limit}
        if after:
            params |= {"at": after.created_at, "id": after.id}
        found = await self._all(
            f"SELECT {_COLUMNS} FROM documents {where}"
            "ORDER BY created_at DESC, id DESC LIMIT :limit",
            params,
        )
        return [_document(row) for row in found]

    async def passages(self, document_id: UUID) -> builtins.list[StoredPassage]:
        found = await self._all(
            "SELECT position, page, text FROM chunks WHERE document_id = :id ORDER BY position",
            {"id": document_id},
        )
        return [StoredPassage(**row) for row in found]

    async def retry(self, document_id: UUID, now: datetime) -> bool:
        try:
            found = await self._all(
                "UPDATE documents SET status = 'queued', attempts = 0, error = NULL, "
                "retry_after = :now, updated_at = :now "
                "WHERE id = :id AND status = 'failed' RETURNING id",
                {"id": document_id, "now": now},
            )
        except IntegrityError as exc:
            if any(name in str(exc.orig) for name in _LIVE_INDEXES):
                raise DuplicateDocument from exc
            raise
        return bool(found)

    async def retire(self, document_id: UUID, now: datetime) -> bool:
        found = await self._all(
            "UPDATE documents SET status = 'retired', lease_expires_at = NULL, updated_at = :now "
            "WHERE id = :id AND status <> 'retired' RETURNING id",
            {"id": document_id, "now": now},
        )
        return bool(found)

    async def add_event(
        self, document_id: UUID, actor_uid: str, action: str, now: datetime
    ) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO case_events (document_id, actor_uid, action, created_at) "
                "VALUES (:id, :actor, :action, :now)"
            ),
            {"id": document_id, "actor": actor_uid, "action": action, "now": now},
        )


class SqlDocumentStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlDocumentRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlDocumentRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc


class SqlPassageSearch:
    """Exact search: every live passage is compared. Add an index only if this gets slow."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def nearest(self, vector: list[float], model: str, limit: int) -> list[FoundPassage]:
        try:
            async with self._engine.connect() as conn:
                found = await conn.execute(
                    text(
                        "SELECT kind, document_id, filename, page, text FROM ("
                        "SELECT 'document' AS kind, ch.document_id, d.filename, ch.page, "
                        "ch.text, ch.embedding <=> CAST(:query AS vector) AS distance "
                        "FROM chunks ch JOIN documents d ON d.id = ch.document_id "
                        "WHERE d.status = 'ready' AND ch.embedding_model = :model "
                        "UNION ALL "
                        "SELECT 'precedent', id, 'Precedent · ' || department, NULL, note, "
                        "embedding <=> CAST(:query AS vector) FROM precedents "
                        "WHERE status = 'ready' AND embedding_model = :model"
                        ") AS found ORDER BY distance LIMIT :limit"
                    ),
                    {"query": str(vector), "model": model, "limit": limit},
                )
                return [FoundPassage(**row) for row in found.mappings()]
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
