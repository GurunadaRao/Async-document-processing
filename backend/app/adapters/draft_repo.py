"""SQL for the draft queue. The conditions match `docs/db/queries.sql`."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.domain.drafts import Draft, DraftClaim
from app.domain.errors import DatabaseUnavailable

_CURRENT = "WHERE case_id = :id AND status = 'processing' AND attempts = :attempt "


def _of(claim: DraftClaim) -> dict[str, Any]:
    return {"id": claim.case_id, "attempt": claim.attempt}


class SqlDraftRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def _rows(self, sql: str, params: dict[str, Any]) -> list[Any]:
        return list((await self._conn.execute(text(sql), params)).mappings())

    async def fail_exhausted(self, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE draft_jobs SET status = 'failed', lease_expires_at = NULL, "
                "updated_at = :now "
                "WHERE status = 'processing' AND lease_expires_at < :now AND attempts >= 3"
            ),
            {"now": now},
        )

    async def claim(self, now: datetime, lease_until: datetime) -> DraftClaim | None:
        found = await self._rows(
            "UPDATE draft_jobs SET status = 'processing', attempts = attempts + 1, "
            "lease_expires_at = :lease, updated_at = :now WHERE case_id = ("
            "SELECT j.case_id FROM draft_jobs j JOIN cases c ON c.id = j.case_id "
            "WHERE c.status = 'pending_approval' AND (j.status = 'queued' "
            "OR (j.status = 'processing' AND j.lease_expires_at < :now)) "
            "AND j.attempts < 3 AND j.retry_after <= :now "
            "ORDER BY j.created_at FOR UPDATE OF j SKIP LOCKED LIMIT 1) "
            "RETURNING case_id, attempts",
            {"now": now, "lease": lease_until},
        )
        return DraftClaim(found[0]["case_id"], found[0]["attempts"]) if found else None

    async def release(self, claim: DraftClaim, retry_after: datetime, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE draft_jobs SET status = 'queued', attempts = attempts - 1, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def fail_attempt(self, claim: DraftClaim, retry_after: datetime, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE draft_jobs SET "
                "status = CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def finish(self, claim: DraftClaim, draft: Draft | None, now: datetime) -> bool:
        """False, saving nothing, if the claim is stale or the question has been answered."""
        done = await self._rows(
            "UPDATE draft_jobs SET status = 'done', lease_expires_at = NULL, updated_at = :now "
            + _CURRENT
            + "RETURNING case_id",
            _of(claim) | {"now": now},
        )
        if not done or draft is None:
            return bool(done)
        saved = await self._rows(
            "UPDATE cases SET draft_answer = :answer, "
            "draft_citations = CAST(:citations AS jsonb), updated_at = :now "
            "WHERE id = :id AND status = 'pending_approval' RETURNING id",
            {
                "id": claim.case_id,
                "answer": draft.answer,
                "citations": json.dumps(draft.citations),
                "now": now,
            },
        )
        if not saved:
            return False
        await self._conn.execute(
            text(
                "INSERT INTO case_events (case_id, actor_uid, action, created_at) "
                "VALUES (:id, 'system', 'drafted', :now)"
            ),
            {"id": claim.case_id, "now": now},
        )
        return True


class SqlDraftStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlDraftRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlDraftRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
