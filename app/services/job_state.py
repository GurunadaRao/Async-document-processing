"""The only module allowed to write jobs.status.

Every state-changing writer carries lease_epoch and returns a boolean (or Claim)
so callers can branch on stale-epoch / lost-race outcomes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Job
from app.services.audit import record_audit


@dataclass(frozen=True, slots=True)
class Claim:
    """Fencing token and attempt counter returned by a successful claim."""

    epoch: int
    attempts: int


async def claim(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    lease_seconds: int | None = None,
) -> Claim | None:
    """Atomically claim a job for processing, incrementing attempts and lease_epoch."""
    ttl = lease_seconds if lease_seconds is not None else get_settings().lease_seconds
    stmt = (
        update(Job)
        .where(
            Job.id == job_id,
            Job.attempts < Job.max_attempts,
            or_(
                and_(
                    Job.status.in_(("queued", "retrying")),
                    or_(
                        Job.lease_expires_at.is_(None),
                        Job.lease_expires_at < func.now(),
                    ),
                ),
                and_(
                    Job.status == "processing",
                    Job.lease_expires_at < func.now(),
                ),
            ),
        )
        .values(
            status="processing",
            attempts=Job.attempts + 1,
            lease_epoch=Job.lease_epoch + 1,
            lease_expires_at=func.now() + timedelta(seconds=ttl),
            started_at=func.coalesce(Job.started_at, func.now()),
            next_retry_at=None,
        )
        .returning(Job.lease_epoch, Job.attempts)
    )
    row = (await session.execute(stmt)).first()
    if row is None:
        return None
    return Claim(epoch=int(row.lease_epoch), attempts=int(row.attempts))


async def finish(
    session: AsyncSession,
    job_id: uuid.UUID,
    epoch: int,
    chunk_count: int,
) -> bool:
    """Mark a processing job done if lease_epoch matches."""
    stmt = (
        update(Job)
        .where(
            Job.id == job_id,
            Job.lease_epoch == epoch,
            Job.status == "processing",
        )
        .values(
            status="done",
            stage="done",
            progress=100,
            finished_at=func.now(),
            chunk_count=chunk_count,
            lease_expires_at=None,
            last_error=None,
            error_class=None,
        )
        .returning(Job.id)
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def fail(
    session: AsyncSession,
    job_id: uuid.UUID,
    epoch: int,
    error_class: str,
    message: str,
) -> bool:
    """Mark a processing job failed if lease_epoch matches."""
    stmt = (
        update(Job)
        .where(
            Job.id == job_id,
            Job.lease_epoch == epoch,
            Job.status == "processing",
        )
        .values(
            status="failed",
            error_class=error_class,
            last_error=message,
            finished_at=func.now(),
            lease_expires_at=None,
        )
        .returning(Job.id)
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def schedule_retry(
    session: AsyncSession,
    job_id: uuid.UUID,
    epoch: int,
    error_class: str,
    message: str,
    *,
    backoff_base_seconds: int = 10,
) -> bool:
    """Transition a processing job to retrying, clearing lease_expires_at (D2)."""
    stmt = (
        update(Job)
        .where(
            Job.id == job_id,
            Job.lease_epoch == epoch,
            Job.status == "processing",
            Job.attempts < Job.max_attempts,
        )
        .values(
            status="retrying",
            error_class=error_class,
            last_error=message,
            next_retry_at=func.now()
            + (func.power(2, Job.attempts) * timedelta(seconds=backoff_base_seconds)),
            lease_expires_at=None,
        )
        .returning(Job.id)
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def reclaim_expired(
    session: AsyncSession,
    *,
    limit: int = 100,
) -> list[uuid.UUID]:
    """Return expired processing jobs with remaining attempts back to queued (D3)."""
    candidates = (
        select(Job.id)
        .where(
            Job.status == "processing",
            Job.lease_expires_at < func.now(),
            Job.attempts < Job.max_attempts,
        )
        .order_by(Job.lease_expires_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
        .cte("reclaim_candidates")
    )
    stmt = (
        update(Job)
        .where(Job.id == candidates.c.id)
        .values(
            status="queued",
            lease_expires_at=None,
            dispatched_at=None,
        )
        .returning(Job.id)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return list(rows)


async def replay(
    session: AsyncSession,
    job_id: uuid.UUID,
    operator: str,
    reason: str,
) -> bool:
    """Reset a terminal job to queued, incrementing lease_epoch and writing audit_log (D4)."""
    row = (
        await session.execute(
            select(Job)
            .where(Job.id == job_id, Job.status.in_(("failed", "done")))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        return False

    prior_state = {
        "status": row.status,
        "attempts": row.attempts,
        "lease_epoch": row.lease_epoch,
        "last_error": row.last_error,
        "error_class": row.error_class,
        "stage": row.stage,
    }
    current_epoch = row.lease_epoch

    stmt = (
        update(Job)
        .where(
            Job.id == job_id,
            Job.lease_epoch == current_epoch,
            Job.status.in_(("failed", "done")),
        )
        .values(
            status="queued",
            lease_epoch=Job.lease_epoch + 1,
            attempts=0,
            lease_expires_at=None,
            next_retry_at=None,
            dispatched_at=None,
            last_error=None,
            error_class=None,
            stage=None,
            progress=0,
            started_at=None,
            finished_at=None,
        )
        .returning(Job.id)
    )
    if (await session.execute(stmt)).scalar_one_or_none() is None:
        return False

    record_audit(
        session,
        action="replay",
        job_id=job_id,
        operator=operator,
        reason=reason,
        prior_state=prior_state,
    )
    return True


async def expire_exhausted(session: AsyncSession) -> int:
    """Fail active/waiting jobs that have exhausted their attempt budget."""
    stmt = (
        update(Job)
        .where(
            Job.status.in_(("queued", "retrying", "processing")),
            Job.attempts >= Job.max_attempts,
            or_(
                Job.lease_expires_at.is_(None),
                Job.lease_expires_at < func.now(),
            ),
        )
        .values(
            status="failed",
            error_class="exhausted",
            last_error=func.coalesce(Job.last_error, "attempts exhausted"),
            finished_at=func.now(),
            lease_expires_at=None,
        )
        .returning(Job.id)
    )
    return len((await session.execute(stmt)).scalars().all())


async def due_retries(session: AsyncSession, limit: int = 100) -> list[uuid.UUID]:
    """Return retrying job IDs whose next_retry_at has passed."""
    stmt = (
        select(Job.id)
        .where(
            Job.status == "retrying",
            Job.next_retry_at <= func.now(),
            Job.attempts < Job.max_attempts,
        )
        .order_by(Job.next_retry_at.asc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return list(rows)
