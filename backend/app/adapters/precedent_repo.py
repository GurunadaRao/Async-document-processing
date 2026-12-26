"""SQL for precedents: the admin's list and the worker's queue. Writing one is in `case_repo`."""

import builtins
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.domain.cases import Position
from app.domain.errors import DatabaseUnavailable
from app.domain.precedents import Precedent, PrecedentClaim

COLUMNS = "id, department, note, status, created_at"
_CURRENT = "WHERE id = :id AND status = 'processing' AND attempts = :attempt "


def _of(claim: PrecedentClaim) -> dict[str, Any]:
    return {"id": claim.precedent_id, "attempt": claim.attempt}


class SqlPrecedentRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def _rows(self, sql: str, params: dict[str, Any]) -> list[Any]:
        return list((await self._conn.execute(text(sql), params)).mappings())

    async def get(self, precedent_id: UUID) -> Precedent | None:
        found = await self._rows(
            f"SELECT {COLUMNS} FROM precedents WHERE id = :id", {"id": precedent_id}
        )
        return Precedent(**found[0]) if found else None

    async def list(self, after: Position | None, limit: int) -> list[Precedent]:
        found = await self._rows(
            f"SELECT {COLUMNS} FROM precedents "
            "WHERE CAST(:at AS timestamptz) IS NULL "
            "OR (created_at, id) < (CAST(:at AS timestamptz), CAST(:after AS uuid)) "
            "ORDER BY created_at DESC, id DESC LIMIT :limit",
            {
                "at": after.created_at if after else None,
                "after": after.id if after else None,
                "limit": limit,
            },
        )
        return [Precedent(**row) for row in found]

    async def retire(self, precedent_id: UUID, uid: str, now: datetime) -> bool:
        found = await self._rows(
            "UPDATE precedents SET status = 'retired', lease_expires_at = NULL, "
            "updated_at = :now WHERE id = :id AND status <> 'retired' RETURNING case_id",
            {"id": precedent_id, "now": now},
        )
        if not found:
            return False
        await self._conn.execute(
            text(
                "INSERT INTO case_events (case_id, actor_uid, action, created_at) "
                "VALUES (:case_id, :uid, 'precedent_retired', :now)"
            ),
            {"case_id": found[0]["case_id"], "uid": uid, "now": now},
        )
        return True

    async def fail_exhausted(self, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE precedents SET status = 'failed', lease_expires_at = NULL, "
                "updated_at = :now "
                "WHERE status = 'processing' AND lease_expires_at < :now AND attempts >= 3"
            ),
            {"now": now},
        )

    async def claim(self, now: datetime, lease_until: datetime) -> PrecedentClaim | None:
        found = await self._rows(
            "UPDATE precedents SET status = 'processing', attempts = attempts + 1, "
            "lease_expires_at = :lease, updated_at = :now WHERE id = ("
            "SELECT id FROM precedents "
            "WHERE (status = 'queued' OR (status = 'processing' AND lease_expires_at < :now)) "
            "AND attempts < 3 AND retry_after <= :now "
            "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) "
            "RETURNING id, attempts, department, note",
            {"now": now, "lease": lease_until},
        )
        if not found:
            return None
        row = found[0]
        return PrecedentClaim(row["id"], row["attempts"], row["department"], row["note"])

    async def release(self, claim: PrecedentClaim, retry_after: datetime, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE precedents SET status = 'queued', attempts = attempts - 1, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def fail_attempt(
        self, claim: PrecedentClaim, retry_after: datetime, now: datetime
    ) -> None:
        await self._conn.execute(
            text(
                "UPDATE precedents SET "
                "status = CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def publish(
        self, claim: PrecedentClaim, vector: builtins.list[float], model: str, now: datetime
    ) -> bool:
        return bool(
            await self._rows(
                "UPDATE precedents SET status = 'ready', lease_expires_at = NULL, "
                "embedding = CAST(:vector AS vector), embedding_model = :model, "
                "updated_at = :now " + _CURRENT + "RETURNING id",
                _of(claim) | {"vector": str(vector), "model": model, "now": now},
            )
        )


class SqlPrecedentStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlPrecedentRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlPrecedentRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
