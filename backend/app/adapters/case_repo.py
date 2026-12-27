"""SQL for cases. The conditions match `docs/db/queries.sql`."""

import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.precedent_repo import COLUMNS as PRECEDENT_COLUMNS
from app.domain.cases import (
    EXCERPT_CHARS,
    Case,
    CaseCounts,
    CaseType,
    Dispute,
    Event,
    ListedCase,
    NewReport,
    Position,
    Priority,
    Rating,
    Report,
    Status,
)
from app.domain.duplicates import Candidate
from app.domain.errors import DatabaseUnavailable
from app.domain.notifications import AUDIENCE, Audience, Kind
from app.domain.policy import Scope, ScopeKind
from app.domain.precedents import Precedent
from app.domain.triage import TriageRun

_AFTER = """
  AND (CAST(:status AS text) IS NULL OR c.status = :status)
  AND (NOT CAST(:escalated AS boolean)
       OR (c.escalation_level > 0 AND c.status <> 'resolved'))
  AND (CAST(:after_at AS timestamptz) IS NULL
       OR (c.created_at, c.id) < (CAST(:after_at AS timestamptz), CAST(:after_id AS uuid)))
ORDER BY c.created_at DESC, c.id DESC
LIMIT :limit
"""

_LIST_OWN = f"""
SELECT c.id, c.tracking_id, c.type, c.department, c.status, c.ward, c.created_at,
       CASE WHEN c.status = 'resolved' THEN c.resolution END AS resolution,
       left(r.description, :excerpt) AS excerpt
FROM cases c
JOIN LATERAL (
    SELECT description FROM case_reports
    WHERE case_id = c.id AND reporter_uid = :uid
    ORDER BY created_at LIMIT 1
) r ON true
WHERE true {_AFTER}
"""

# Rows with in_scope false are the caller's own reports outside their department:
# staff-only columns are NULL and the excerpt is their own text.
_LIST_STAFF = f"""
SELECT c.id, c.tracking_id, c.type, c.department, c.status, c.ward, c.created_at,
       s.in_scope,
       CASE WHEN c.status = 'resolved' THEN c.resolution END AS resolution,
       CASE WHEN s.in_scope THEN c.priority END AS priority,
       CASE WHEN s.in_scope THEN c.deadline_at END AS deadline_at,
       CASE WHEN s.in_scope THEN c.escalation_level END AS escalation_level,
       CASE WHEN s.in_scope THEN c.status <> 'resolved' AND c.deadline_at < :now END AS overdue,
       CASE WHEN s.in_scope THEN n.report_count END AS report_count,
       CASE WHEN s.in_scope THEN c.clock_started_at END AS clock_started_at,
       left(CASE WHEN s.in_scope THEN n.first_description ELSE o.description END, :excerpt)
           AS excerpt
FROM cases c
CROSS JOIN LATERAL (
    SELECT CAST(:everything AS boolean)
        OR coalesce(c.department = CAST(:department AS text), false) AS in_scope
) s
JOIN LATERAL (
    SELECT count(*) AS report_count,
           (array_agg(description ORDER BY created_at))[1] AS first_description
    FROM case_reports WHERE case_id = c.id
) n ON true
LEFT JOIN LATERAL (
    SELECT description FROM case_reports
    WHERE case_id = c.id AND reporter_uid = :uid ORDER BY created_at LIMIT 1
) o ON true
WHERE (s.in_scope OR (o.description IS NOT NULL AND NOT CAST(:escalated AS boolean)))
  {_AFTER}
"""


_COUNT_OWN = """
SELECT c.status, count(*) AS total FROM cases c
WHERE EXISTS (SELECT 1 FROM case_reports r WHERE r.case_id = c.id AND r.reporter_uid = :uid)
GROUP BY c.status
"""

_COUNT_STAFF = """
SELECT c.status, count(*) AS total,
       count(*) FILTER (WHERE c.status <> 'resolved' AND c.deadline_at < :now) AS overdue,
       count(*) FILTER (WHERE c.status <> 'resolved' AND c.escalation_level > 0) AS escalated
FROM cases c
WHERE CAST(:everything AS boolean) OR c.department = CAST(:department AS text)
GROUP BY c.status
"""


def _listed(row: RowMapping) -> ListedCase:
    values: dict[str, Any] = dict(row)
    values["type"] = CaseType(values["type"])
    values["status"] = Status(values["status"])
    if values.get("priority"):
        values["priority"] = Priority(values["priority"])
    return ListedCase(**values)


class SqlCaseRepository:
    def __init__(self, conn: AsyncConnection) -> None:
        self._conn = conn

    async def _all(self, sql: str, params: Mapping[str, object]) -> list[RowMapping]:
        return list((await self._conn.execute(text(sql), dict(params))).mappings())

    async def lock_reporter(self, uid: str) -> None:
        await self._conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:uid, 0))"), {"uid": uid}
        )

    async def case_for_key(self, uid: str, key: UUID) -> UUID | None:
        found = await self._all(
            "SELECT case_id FROM case_reports WHERE reporter_uid = :uid AND idempotency_key = :key",
            {"uid": uid, "key": key},
        )
        return found[0]["case_id"] if found else None

    async def report_times_since(self, uid: str, since: datetime) -> list[datetime]:
        found = await self._all(
            "SELECT created_at FROM case_reports "
            "WHERE reporter_uid = :uid AND created_at > :since ORDER BY created_at",
            {"uid": uid, "since": since},
        )
        return [row["created_at"] for row in found]

    async def create_case(
        self,
        report: NewReport,
        *,
        tracking_id: str,
        status: Status,
        deadline_at: datetime,
        now: datetime,
    ) -> UUID | None:
        found = await self._all(
            "INSERT INTO cases (tracking_id, type, department, status, ward, deadline_at, "
            "clock_started_at, created_at, updated_at) "
            "VALUES (:tracking_id, :type, :department, :status, :ward, :deadline_at, "
            ":now, :now, :now) ON CONFLICT (tracking_id) DO NOTHING RETURNING id",
            {
                "tracking_id": tracking_id,
                "type": report.type,
                "department": report.department,
                "status": status,
                "ward": report.ward,
                "deadline_at": deadline_at,
                "now": now,
            },
        )
        return found[0]["id"] if found else None

    async def add_report(
        self,
        case_id: UUID,
        uid: str,
        key: UUID,
        report: NewReport,
        now: datetime,
        photo_key: str | None = None,
    ) -> UUID:
        fields = asdict(report)
        found = await self._all(
            "INSERT INTO case_reports (case_id, reporter_uid, idempotency_key, description, "
            "ward, latitude, longitude, created_at, photo_key) VALUES (:case_id, :uid, :key, "
            ":description, :ward, :latitude, :longitude, :now, :photo_key) RETURNING id",
            {
                "case_id": case_id,
                "uid": uid,
                "key": key,
                "description": fields["description"],
                "ward": fields["ward"],
                "latitude": fields["latitude"],
                "longitude": fields["longitude"],
                "now": now,
                "photo_key": photo_key,
            },
        )
        return found[0]["id"]

    async def add_embedding(self, report_id: UUID, vector: list[float], model: str) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO report_embeddings (report_id, embedding, embedding_model) "
                "VALUES (:id, CAST(:vector AS vector), :model)"
            ),
            {"id": report_id, "vector": str(vector), "model": model},
        )

    async def lock_matching(self, case_type: CaseType, department: str) -> None:
        await self._conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 1))"),
            {"key": f"{case_type.value}:{department}"},
        )

    async def duplicate_candidates(
        self, case_type: CaseType, department: str, model: str
    ) -> list[Candidate]:
        found = await self._all(
            "SELECT c.id, coalesce(r.ward, c.ward) AS ward, r.latitude, r.longitude, "
            "CAST(e.embedding AS text) AS vector FROM cases c "
            "JOIN LATERAL (SELECT id, ward, latitude, longitude FROM case_reports "
            "WHERE case_id = c.id ORDER BY created_at LIMIT 1) r ON true "
            "JOIN report_embeddings e ON e.report_id = r.id AND e.embedding_model = :model "
            "WHERE c.type = :type AND c.department = :department AND c.status <> 'resolved'",
            {"type": case_type.value, "department": department, "model": model},
        )
        return [
            Candidate(
                row["id"],
                row["ward"],
                row["latitude"],
                row["longitude"],
                json.loads(row["vector"]),
            )
            for row in found
        ]

    async def lock_unresolved(self, case_id: UUID) -> bool:
        found = await self._all(
            "SELECT id FROM cases WHERE id = :id AND status <> 'resolved' FOR UPDATE",
            {"id": case_id},
        )
        return bool(found)

    async def boost_priority(
        self, case_id: UUID, priority: Priority, deadline_at: datetime, now: datetime
    ) -> bool:
        found = await self._all(
            "UPDATE cases SET priority = :priority, deadline_at = :deadline_at, "
            "priority_boosted = true, updated_at = :now "
            "WHERE id = :id AND type = 'problem' AND NOT priority_boosted RETURNING id",
            {"id": case_id, "priority": priority.value, "deadline_at": deadline_at, "now": now},
        )
        return bool(found)

    async def move_report(self, report_id: UUID, from_case: UUID, to_case: UUID) -> None:
        await self._conn.execute(
            text("UPDATE case_reports SET case_id = :to WHERE id = :id AND case_id = :from"),
            {"id": report_id, "from": from_case, "to": to_case},
        )

    async def restart_draft(self, case_id: UUID, now: datetime) -> None:
        await self._conn.execute(
            text("UPDATE cases SET draft_answer = NULL, draft_citations = NULL WHERE id = :id"),
            {"id": case_id},
        )
        await self._conn.execute(
            text(
                "UPDATE triage_runs SET status = 'queued', attempts = 0, lease_expires_at = NULL, "
                "retry_after = :now, updated_at = :now WHERE case_id = :id"
            ),
            {"id": case_id, "now": now},
        )

    async def notify_one(self, uid: str, case_id: UUID, kind: Kind, now: datetime) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO notifications (uid, case_id, kind, created_at, push_after) "
                "VALUES (:uid, :case_id, :kind, :now, :now)"
            ),
            {"uid": uid, "case_id": case_id, "kind": kind.value, "now": now},
        )

    async def change_status(
        self,
        case_id: UUID,
        *,
        from_statuses: tuple[Status, ...],
        to: Status,
        department: str,
        resolution: str | None,
        now: datetime,
    ) -> bool:
        # The WHERE clause is rechecked after a concurrent update commits, so one caller wins.
        found = await self._all(
            "UPDATE cases SET status = :to, updated_at = :now, "
            "resolution = CAST(:resolution AS text), "
            "resolved_at = CASE WHEN CAST(:to AS text) = 'resolved' "
            "THEN CAST(:now AS timestamptz) END "
            "WHERE id = :id AND status = ANY(:from_statuses) AND department = :department "
            "RETURNING id",
            {
                "id": case_id,
                "to": to.value,
                "from_statuses": [s.value for s in from_statuses],
                "department": department,
                "resolution": resolution,
                "now": now,
            },
        )
        return bool(found)

    async def set_priority(
        self, case: Case, priority: Priority, deadline_at: datetime, now: datetime
    ) -> bool:
        found = await self._all(
            "UPDATE cases SET priority = :priority, deadline_at = :deadline_at, updated_at = :now "
            "WHERE id = :id AND type = 'problem' AND status <> 'resolved' "
            "AND priority = :seen AND department = :department RETURNING id",
            {
                "id": case.id,
                "priority": priority.value,
                "deadline_at": deadline_at,
                "now": now,
                "seen": case.priority.value,
                "department": case.department,
            },
        )
        return bool(found)

    async def reassign(self, case: Case, department: str, now: datetime) -> bool:
        found = await self._all(
            "UPDATE cases SET department = :to, updated_at = :now "
            "WHERE id = :id AND status <> 'resolved' AND department = :seen "
            "AND department <> :to RETURNING id",
            {"id": case.id, "to": department, "seen": case.department, "now": now},
        )
        return bool(found)

    async def reopen(self, case: Case, deadline_at: datetime, now: datetime) -> bool:
        # The update locks the row, so a rating in flight waits and then sees the case open.
        found = await self._all(
            "UPDATE cases SET status = 'open', resolved_at = NULL, escalation_level = 1, "
            "clock_started_at = :now, deadline_at = :deadline_at, updated_at = :now "
            "WHERE id = :id AND type = 'problem' AND status = 'resolved' "
            "AND priority = :seen RETURNING id",
            {"id": case.id, "deadline_at": deadline_at, "now": now, "seen": case.priority.value},
        )
        return bool(found)

    async def add_dispute(self, case_id: UUID, uid: str, reason: str, now: datetime) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO case_disputes (case_id, reporter_uid, reason, created_at) "
                "VALUES (:id, :uid, :reason, :now)"
            ),
            {"id": case_id, "uid": uid, "reason": reason, "now": now},
        )

    async def dispute(self, case_id: UUID) -> Dispute | None:
        found = await self._all(
            "SELECT reason, created_at FROM case_disputes WHERE case_id = :id", {"id": case_id}
        )
        return Dispute(**found[0]) if found else None

    async def clear_ratings(self, case_id: UUID) -> None:
        await self._conn.execute(
            text("DELETE FROM case_ratings WHERE case_id = :id"), {"id": case_id}
        )

    async def rating(self, case_id: UUID, uid: str) -> Rating | None:
        found = await self._all(
            "SELECT rating, comment, created_at FROM case_ratings "
            "WHERE case_id = :id AND reporter_uid = :uid",
            {"id": case_id, "uid": uid},
        )
        return Rating(**found[0]) if found else None

    async def add_rating(
        self, case_id: UUID, uid: str, rating: int, comment: str | None, now: datetime
    ) -> Rating | None:
        # FOR SHARE makes a rating wait for a dispute in progress, then recheck the status.
        found = await self._all(
            "INSERT INTO case_ratings (case_id, reporter_uid, rating, comment, created_at) "
            "SELECT c.id, :uid, CAST(:rating AS smallint), CAST(:comment AS text), "
            "CAST(:now AS timestamptz) FROM cases c "
            "WHERE c.id = :id AND c.status = 'resolved' AND EXISTS ("
            "SELECT 1 FROM case_reports WHERE case_id = c.id AND reporter_uid = :uid) "
            "FOR SHARE OF c ON CONFLICT (case_id, reporter_uid) DO NOTHING "
            "RETURNING rating, comment, created_at",
            {"id": case_id, "uid": uid, "rating": rating, "comment": comment, "now": now},
        )
        return Rating(**found[0]) if found else None

    async def add_event(
        self,
        case_id: UUID,
        actor_uid: str,
        action: str,
        now: datetime,
        detail: Mapping[str, object] | None = None,
    ) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO case_events (case_id, actor_uid, action, detail, created_at) "
                "VALUES (:case_id, :actor, :action, CAST(:detail AS jsonb), :now)"
            ),
            {
                "case_id": case_id,
                "actor": actor_uid,
                "action": action,
                "detail": json.dumps(detail or {}),
                "now": now,
            },
        )

    async def open_problem_counts(self) -> dict[str, int]:
        found = await self._all(
            "SELECT department, count(*) AS open FROM cases "
            "WHERE type = 'problem' AND status <> 'resolved' GROUP BY department",
            {},
        )
        return {row["department"]: row["open"] for row in found}

    async def escalation_candidates(self) -> list[Case]:
        found = await self._all(
            "SELECT id FROM cases WHERE type = 'problem' AND status <> 'resolved' "
            "AND escalation_level < 2 ORDER BY deadline_at",
            {},
        )
        cases = [await self.get_case(row["id"]) for row in found]
        return [case for case in cases if case is not None]

    async def escalate(self, case: Case, level: int, now: datetime) -> bool:
        found = await self._all(
            "UPDATE cases SET escalation_level = :level, updated_at = :now "
            "WHERE id = :id AND status <> 'resolved' AND escalation_level = :level - 1 "
            "AND deadline_at = :seen RETURNING id",
            {"id": case.id, "level": level, "seen": case.deadline_at, "now": now},
        )
        return bool(found)

    async def record_job_run(self, name: str, now: datetime) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO job_runs (name, last_succeeded_at) VALUES (:name, :now) "
                "ON CONFLICT (name) DO UPDATE SET last_succeeded_at = excluded.last_succeeded_at"
            ),
            {"name": name, "now": now},
        )

    async def queue_triage(self, case_id: UUID, now: datetime) -> None:
        await self._conn.execute(
            text(
                "INSERT INTO triage_runs (case_id, retry_after, created_at, updated_at) "
                "VALUES (:id, :now, :now, :now) ON CONFLICT DO NOTHING"
            ),
            {"id": case_id, "now": now},
        )

    async def triage_run(self, case_id: UUID) -> TriageRun | None:
        found = await self._all(
            "SELECT status, classified_at IS NOT NULL AS classified, suggested_department, "
            "routine, urgency, reason FROM triage_runs WHERE case_id = :id",
            {"id": case_id},
        )
        if not found:
            return None
        values: dict[str, Any] = dict(found[0])
        if values["urgency"]:
            values["urgency"] = Priority(values["urgency"])
        return TriageRun(**values)

    async def lock_live_sources(self, ids: list[UUID]) -> int:
        documents = await self._all(
            "SELECT id FROM documents WHERE id = ANY(:ids) AND status = 'ready' FOR SHARE",
            {"ids": ids},
        )
        precedents = await self._all(
            "SELECT id FROM precedents WHERE id = ANY(:ids) AND status = 'ready' FOR SHARE",
            {"ids": ids},
        )
        return len(documents) + len(precedents)

    async def add_precedent(
        self, case_id: UUID, uid: str, note: str, now: datetime
    ) -> Precedent | None:
        await self._conn.execute(  # a failed one may be written again
            text(
                "UPDATE precedents SET status = 'retired', updated_at = :now "
                "WHERE case_id = :id AND status = 'failed'"
            ),
            {"id": case_id, "now": now},
        )
        # FOR SHARE makes this wait for a dispute in progress, then recheck the status.
        found = await self._all(
            "INSERT INTO precedents (case_id, department, note, confirmed_by, retry_after, "
            "created_at, updated_at) SELECT c.id, c.department, CAST(:note AS text), :uid, "
            "CAST(:now AS timestamptz), CAST(:now AS timestamptz), CAST(:now AS timestamptz) "
            "FROM cases c WHERE c.id = :id AND c.status = 'resolved' FOR SHARE OF c "
            "ON CONFLICT (case_id) WHERE status <> 'retired' DO NOTHING "
            f"RETURNING {PRECEDENT_COLUMNS}",
            {"id": case_id, "uid": uid, "note": note, "now": now},
        )
        return Precedent(**found[0]) if found else None

    async def precedent(self, case_id: UUID) -> Precedent | None:
        found = await self._all(
            f"SELECT {PRECEDENT_COLUMNS} FROM precedents "
            "WHERE case_id = :id AND status <> 'retired'",
            {"id": case_id},
        )
        return Precedent(**found[0]) if found else None

    async def retire_precedent(self, case_id: UUID, now: datetime) -> None:
        await self._conn.execute(
            text(
                "UPDATE precedents SET status = 'retired', lease_expires_at = NULL, "
                "updated_at = :now WHERE case_id = :id AND status <> 'retired'"
            ),
            {"id": case_id, "now": now},
        )

    async def notify(
        self, case_id: UUID, kind: Kind, now: datetime, audience: Audience | None = None
    ) -> None:
        audience = audience or AUDIENCE[kind]
        await self._conn.execute(
            text(
                "INSERT INTO notifications (uid, case_id, kind, created_at, push_after) "
                "SELECT told.uid, :id, :kind, :now, :now FROM ("
                "SELECT reporter_uid AS uid FROM case_reports "
                "WHERE case_id = :id AND CAST(:reporters AS boolean) "
                "UNION "  # someone who is both is told once
                "SELECT s.uid FROM staff s JOIN cases c ON c.id = :id "
                "WHERE CAST(:head AS boolean) AND ("
                "(s.role = 'dept_head' AND s.department = c.department) "
                "OR (s.role = 'commissioner' AND NOT EXISTS (SELECT 1 FROM staff h "
                "WHERE h.role = 'dept_head' AND h.department = c.department))) "
                "UNION SELECT uid FROM staff "
                "WHERE role = 'commissioner' AND CAST(:commissioner AS boolean)) AS told"
            ),
            {
                "id": case_id,
                "kind": kind.value,
                "now": now,
                "reporters": audience.reporters,
                "head": audience.department_head,
                "commissioner": audience.commissioner,
            },
        )

    async def get_case(self, case_id: UUID) -> Case | None:
        found = await self._all(
            "SELECT id, tracking_id, type, department, priority, status, ward, deadline_at, "
            "escalation_level, draft_answer, draft_citations, resolution, created_at, "
            "clock_started_at, resolved_at "
            "FROM cases WHERE id = :id",
            {"id": case_id},
        )
        if not found:
            return None
        values: dict[str, Any] = dict(found[0])
        values["type"] = CaseType(values["type"])
        values["priority"] = Priority(values["priority"])
        values["status"] = Status(values["status"])
        return Case(**values)

    async def reports(self, case_id: UUID) -> list[Report]:
        found = await self._all(
            "SELECT id, ward, reporter_uid, description, latitude, longitude, created_at, "
            "photo_key FROM case_reports WHERE case_id = :id ORDER BY created_at",
            {"id": case_id},
        )
        return [Report(**row) for row in found]

    async def events(self, case_id: UUID) -> list[Event]:
        found = await self._all(
            "SELECT actor_uid, action, detail, created_at "
            "FROM case_events WHERE case_id = :id ORDER BY id",
            {"id": case_id},
        )
        return [Event(**row) for row in found]

    async def case_counts(self, uid: str, scope: Scope, now: datetime) -> CaseCounts:
        staff = scope.kind is not ScopeKind.OWN
        rows = await self._all(
            _COUNT_STAFF if staff else _COUNT_OWN,
            {"uid": uid, "now": now}
            | (
                {"everything": scope.kind is ScopeKind.ALL, "department": scope.department}
                if staff
                else {}
            ),
        )
        by_status = {Status(row["status"]): int(row["total"]) for row in rows}
        if not staff:
            return CaseCounts(by_status, None, None)
        return CaseCounts(
            by_status,
            sum(int(row["overdue"]) for row in rows),
            sum(int(row["escalated"]) for row in rows),
        )

    async def list_cases(
        self,
        uid: str,
        scope: Scope,
        *,
        status: Status | None,
        after: Position | None,
        limit: int,
        now: datetime,
        escalated: bool = False,
    ) -> list[ListedCase]:
        params: dict[str, object] = {
            "uid": uid,
            "status": status,
            "after_at": after.created_at if after else None,
            "after_id": after.id if after else None,
            "limit": limit,
            "excerpt": EXCERPT_CHARS,
            "escalated": escalated,
        }
        if scope.kind is ScopeKind.OWN:
            if escalated:  # escalation is for staff
                return []
            return [_listed(row) for row in await self._all(_LIST_OWN, params)]
        params |= {
            "everything": scope.kind is ScopeKind.ALL,
            "department": scope.department,
            "now": now,
        }
        return [_listed(row) for row in await self._all(_LIST_STAFF, params)]


class SqlCaseStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlCaseRepository]:
        try:
            async with self._engine.begin() as conn:
                yield SqlCaseRepository(conn)
        except (OSError, InterfaceError, OperationalError) as exc:
            raise DatabaseUnavailable from exc
