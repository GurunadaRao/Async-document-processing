"""SQL for the ingestion worker. The conditions match `docs/db/queries.sql`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.domain.documents import Claim
from app.domain.errors import DatabaseUnavailable
from app.domain.ingestion import Passage

_CURRENT = "WHERE id = :id AND status = 'processing' AND attempts = :attempt "


def _of(claim: Claim) -> dict[str, Any]:
    return {"id": claim.document_id, "attempt": claim.attempt}


class SqlIngestionRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def _rows(self, sql: str, params: dict[str, Any]) -> list[Any]:
        return list((await self._conn.execute(text(sql), params)).mappings())

    async def fail_exhausted(self, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE documents SET status = 'failed', lease_expires_at = NULL, "
                "error = 'attempts exhausted', updated_at = :now "
                "WHERE status = 'processing' AND lease_expires_at < :now AND attempts >= 3"
            ),
            {"now": now},
        )

    async def claim(self, now: datetime, lease_until: datetime) -> Claim | None:
        found = await self._rows(
            "UPDATE documents SET status = 'processing', attempts = attempts + 1, "
            "lease_expires_at = :lease, updated_at = :now WHERE id = ("
            "SELECT id FROM documents "
            "WHERE (status = 'queued' OR (status = 'processing' AND lease_expires_at < :now)) "
            "AND attempts < 3 AND retry_after <= :now "
            "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) "
            "RETURNING id, attempts, filename, content_type",
            {"now": now, "lease": lease_until},
        )
        if not found:
            return None
        row = found[0]
        return Claim(row["id"], row["attempts"], row["filename"], row["content_type"])

    async def content(self, document_id: UUID) -> bytes:
        found = await self._rows(
            "SELECT content FROM document_files WHERE document_id = :id", {"id": document_id}
        )
        return bytes(found[0]["content"])

    async def renew(self, claim: Claim, lease_until: datetime) -> bool:
        return bool(
            await self._rows(
                f"UPDATE documents SET lease_expires_at = :lease {_CURRENT}RETURNING id",
                _of(claim) | {"lease": lease_until},
            )
        )

    async def release(self, claim: Claim, retry_after: datetime, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE documents SET status = 'queued', attempts = attempts - 1, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def fail_attempt(
        self, claim: Claim, error: str, retry_after: datetime, now: datetime
    ) -> None:
        await self._conn.execute(
            text(
                "UPDATE documents SET "
                "status = CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END, "
                "lease_expires_at = NULL, error = :error, retry_after = :after, "
                "updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"error": error, "after": retry_after, "now": now},
        )

    async def publish(
        self,
        claim: Claim,
        passages: list[Passage],
        vectors: list[list[float]],
        model: str,
        now: datetime,
    ) -> bool:
        ready = await self._rows(
            "UPDATE documents SET status = 'ready', lease_expires_at = NULL, error = NULL, "
            f"updated_at = :now {_CURRENT}RETURNING replaces_id",
            _of(claim) | {"now": now},
        )
        if not ready:
            return False
        await self._conn.execute(
            text("DELETE FROM chunks WHERE document_id = :id"), {"id": claim.document_id}
        )
        await self._conn.execute(
            text(
                "INSERT INTO chunks (document_id, position, page, text, embedding, "
                "embedding_model) VALUES (:id, :position, :page, :text, "
                "CAST(:embedding AS vector), :model)"
            ),
            [
                {
                    "id": claim.document_id,
                    "position": passage.position,
                    "page": passage.page,
                    "text": passage.text,
                    "embedding": str(vector),
                    "model": model,
                }
                for passage, vector in zip(passages, vectors, strict=True)
            ],
        )
        await self._event(claim.document_id, "published", now)
        replaced = ready[0]["replaces_id"]
        if replaced is not None:
            retired = await self._rows(
                "UPDATE documents SET status = 'retired', lease_expires_at = NULL, "
                "updated_at = :now WHERE id = :id AND status <> 'retired' RETURNING id",
                {"id": replaced, "now": now},
            )
            if retired:
                await self._event(replaced, "retired", now)
        return True

    async def _event(self, document_id: UUID, action: str, now: datetime) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO case_events (document_id, actor_uid, action, created_at) "
                "VALUES (:id, 'system', :action, :now)"
            ),
            {"id": document_id, "action": action, "now": now},
        )


class SqlIngestionStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlIngestionRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlIngestionRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
