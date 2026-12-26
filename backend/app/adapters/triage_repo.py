"""SQL for the triage queue. The conditions match `docs/db/queries.sql`.

Triage changes cases in the same transaction as its queue, so this repository is a case
repository too.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.case_repo import SqlCaseRepository
from app.domain.drafts import Draft
from app.domain.errors import DatabaseUnavailable
from app.domain.triage import Classification, TriageClaim

_CURRENT = "WHERE case_id = :id AND status = 'processing' AND attempts = :attempt "


def _of(claim: TriageClaim) -> dict[str, Any]:
    return {"id": claim.case_id, "attempt": claim.attempt}


class SqlTriageRepository(SqlCaseRepository):
    async def fail_exhausted(self, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE triage_runs SET status = 'failed', lease_expires_at = NULL, "
                "updated_at = :now "
                "WHERE status = 'processing' AND lease_expires_at < :now AND attempts >= 3"
            ),
            {"now": now},
        )

    async def claim(self, now: datetime, lease_until: datetime) -> TriageClaim | None:
        found = await self._all(
            "UPDATE triage_runs SET status = 'processing', attempts = attempts + 1, "
            "lease_expires_at = :lease, updated_at = :now WHERE case_id = ("
            "SELECT t.case_id FROM triage_runs t JOIN cases c ON c.id = t.case_id "
            "WHERE c.status <> 'resolved' AND (t.status = 'queued' "
            "OR (t.status = 'processing' AND t.lease_expires_at < :now)) "
            "AND t.attempts < 3 AND t.retry_after <= :now "
            "ORDER BY t.created_at FOR UPDATE OF t SKIP LOCKED LIMIT 1) "
            "RETURNING case_id, attempts",
            {"now": now, "lease": lease_until},
        )
        return TriageClaim(found[0]["case_id"], found[0]["attempts"]) if found else None

    async def release(self, claim: TriageClaim, retry_after: datetime, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE triage_runs SET status = 'queued', attempts = attempts - 1, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def fail_attempt(self, claim: TriageClaim, retry_after: datetime, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE triage_runs SET "
                "status = CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END, "
                "lease_expires_at = NULL, retry_after = :after, updated_at = :now " + _CURRENT
            ),
            _of(claim) | {"after": retry_after, "now": now},
        )

    async def save_classification(
        self, claim: TriageClaim, verdict: Classification | None, now: datetime
    ) -> bool:
        """False if the claim is stale. A rejected reply is recorded as asked, with no values."""
        found = await self._all(
            "UPDATE triage_runs SET classified_at = :now, updated_at = :now, "
            "suggested_department = :department, routine = :routine, urgency = :urgency, "
            "reason = :reason " + _CURRENT + "RETURNING case_id",
            _of(claim)
            | {
                "now": now,
                "department": verdict.department if verdict else None,
                "routine": verdict.routine if verdict else None,
                "urgency": verdict.urgency.value if verdict else None,
                "reason": verdict.reason if verdict else None,
            },
        )
        return bool(found)

    async def mark_boosted(self, case_id: UUID) -> None:
        await self._conn.execute(
            text("UPDATE cases SET priority_boosted = true WHERE id = :id"), {"id": case_id}
        )

    async def finish(self, claim: TriageClaim, draft: Draft | None, now: datetime) -> bool:
        """False, saving nothing, if the claim is stale or the case has been resolved."""
        done = await self._all(
            "UPDATE triage_runs SET status = 'done', lease_expires_at = NULL, updated_at = :now "
            + _CURRENT
            + "RETURNING case_id",
            _of(claim) | {"now": now},
        )
        if not done or draft is None:
            return bool(done)
        saved = await self._all(
            "UPDATE cases SET draft_answer = :answer, "
            "draft_citations = CAST(:citations AS jsonb), updated_at = :now "
            "WHERE id = :id AND status <> 'resolved' RETURNING id",
            {
                "id": claim.case_id,
                "answer": draft.answer,
                "citations": json.dumps(draft.citations),
                "now": now,
            },
        )
        if not saved:
            return False
        await self.add_event(claim.case_id, "system", "drafted", now)
        return True


class SqlTriageStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlTriageRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlTriageRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
