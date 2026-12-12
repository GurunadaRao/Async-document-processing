"""Tests for retry scheduling, lease clearing, reclaim_expired, and expire_exhausted."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

from app.models import Job
from app.services import job_state
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def test_schedule_retry_clears_lease_and_sets_next_retry_at(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, job_id = await make_job(status="queued")

    async with session_factory() as session:
        claim = await job_state.claim(session, job_id)
        assert claim is not None
        # Stale epoch must be rejected
        stale = await job_state.schedule_retry(
            session, job_id, claim.epoch - 1, error_class="transient", message="stale"
        )
        assert stale is False

        ok = await job_state.schedule_retry(
            session, job_id, claim.epoch, error_class="transient", message="s3 503"
        )
        assert ok is True
        await session.commit()

    async with session_factory() as session:
        job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one()
        assert job.status == "retrying"
        assert job.lease_expires_at is None
        assert job.next_retry_at is not None
        assert job.error_class == "transient"
        assert job.last_error == "s3 503"


async def test_due_retries_and_claim_at_next_retry_at(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    past = datetime.now(UTC) - timedelta(seconds=5)
    future = datetime.now(UTC) + timedelta(minutes=5)
    _, due_id = await make_job(status="retrying", attempts=1, lease_epoch=1, next_retry_at=past)
    _, not_due_id = await make_job(
        status="retrying", attempts=1, lease_epoch=1, next_retry_at=future
    )

    async with session_factory() as session:
        due = await job_state.due_retries(session, limit=10)
    assert due_id in due
    assert not_due_id not in due

    async with session_factory() as session:
        claim = await job_state.claim(session, due_id)
        await session.commit()
    assert claim == job_state.Claim(epoch=2, attempts=2)


async def test_reclaim_expired_returns_processing_job_to_queued(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    expired = datetime.now(UTC) - timedelta(minutes=1)
    live = datetime.now(UTC) + timedelta(minutes=10)

    _, expired_id = await make_job(
        status="processing",
        attempts=1,
        max_attempts=3,
        lease_epoch=1,
        lease_expires_at=expired,
        dispatched_at=datetime.now(UTC) - timedelta(minutes=16),
    )
    _, live_id = await make_job(
        status="processing",
        attempts=1,
        max_attempts=3,
        lease_epoch=1,
        lease_expires_at=live,
    )

    async with session_factory() as session:
        reclaimed = await job_state.reclaim_expired(session, limit=100)
        await session.commit()

    assert expired_id in reclaimed
    assert live_id not in reclaimed

    async with session_factory() as session:
        job = (await session.execute(select(Job).where(Job.id == expired_id))).scalar_one()
        assert job.status == "queued"
        assert job.lease_expires_at is None
        assert job.dispatched_at is None

        next_claim = await job_state.claim(session, expired_id)
        await session.commit()
    assert next_claim == job_state.Claim(epoch=2, attempts=2)


async def test_expire_exhausted_fails_exhausted_jobs(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, exhausted_id = await make_job(
        status="retrying",
        attempts=3,
        max_attempts=3,
        lease_epoch=3,
        lease_expires_at=None,
    )
    _, active_id = await make_job(
        status="queued",
        attempts=1,
        max_attempts=3,
        lease_epoch=1,
    )

    async with session_factory() as session:
        count = await job_state.expire_exhausted(session)
        await session.commit()
    assert count >= 1

    async with session_factory() as session:
        exhausted = (await session.execute(select(Job).where(Job.id == exhausted_id))).scalar_one()
        active = (await session.execute(select(Job).where(Job.id == active_id))).scalar_one()
        assert exhausted.status == "failed"
        assert exhausted.error_class == "exhausted"
        assert exhausted.finished_at is not None
        assert active.status == "queued"
