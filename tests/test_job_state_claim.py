"""Tests for claim concurrency, epoch fencing, terminal writes, and replay."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

from app.models import AuditLog, Job
from app.services import job_state
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def test_claim_succeeds_and_sets_lease(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, job_id = await make_job(status="queued")

    async with session_factory() as session:
        claim = await job_state.claim(session, job_id)
        await session.commit()

    assert claim == job_state.Claim(epoch=1, attempts=1)

    async with session_factory() as session:
        job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one()
        assert job.status == "processing"
        assert job.attempts == 1
        assert job.lease_epoch == 1
        assert job.lease_expires_at is not None
        assert job.started_at is not None
        assert job.next_retry_at is None


async def test_concurrent_claims_yield_exactly_one_winner(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, job_id = await make_job(status="queued")

    async def _try_claim() -> job_state.Claim | None:
        async with session_factory() as session:
            result = await job_state.claim(session, job_id)
            await session.commit()
            return result

    r1, r2 = await asyncio.gather(_try_claim(), _try_claim())
    winners = [r for r in (r1, r2) if r is not None]
    losers = [r for r in (r1, r2) if r is None]

    assert len(winners) == 1
    assert len(losers) == 1
    assert winners[0] == job_state.Claim(epoch=1, attempts=1)


async def test_finish_and_fail_require_matching_epoch(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, job_id = await make_job(status="queued")

    async with session_factory() as session:
        claim = await job_state.claim(session, job_id)
        await session.commit()
    assert claim is not None

    async with session_factory() as session:
        stale_finish = await job_state.finish(session, job_id, claim.epoch - 1, chunk_count=5)
        stale_fail = await job_state.fail(
            session, job_id, claim.epoch + 1, error_class="permanent", message="stale"
        )
        await session.commit()
    assert stale_finish is False
    assert stale_fail is False

    async with session_factory() as session:
        ok = await job_state.finish(session, job_id, claim.epoch, chunk_count=12)
        await session.commit()
    assert ok is True

    async with session_factory() as session:
        job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one()
        assert job.status == "done"
        assert job.stage == "done"
        assert job.progress == 100
        assert job.chunk_count == 12
        assert job.lease_expires_at is None
        assert job.finished_at is not None


async def test_replay_increments_epoch_and_fences_prior_epoch(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, job_id = await make_job(status="queued")

    async with session_factory() as session:
        first_claim = await job_state.claim(session, job_id)
        assert first_claim is not None
        failed = await job_state.fail(
            session, job_id, first_claim.epoch, error_class="permanent", message="bad pdf"
        )
        assert failed is True
        await session.commit()

    async with session_factory() as session:
        replayed = await job_state.replay(
            session, job_id, operator="admin-1", reason="fixed parser"
        )
        await session.commit()
    assert replayed is True

    async with session_factory() as session:
        job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one()
        assert job.status == "queued"
        assert job.attempts == 0
        assert job.lease_epoch == first_claim.epoch + 1
        assert job.lease_expires_at is None
        assert job.next_retry_at is None
        assert job.last_error is None
        assert job.error_class is None
        assert job.stage is None

        audit = (
            await session.execute(select(AuditLog).where(AuditLog.job_id == job_id))
        ).scalar_one()
        assert audit.action == "replay"
        assert audit.operator == "admin-1"
        assert audit.reason == "fixed parser"
        assert audit.prior_state["status"] == "failed"
        assert audit.prior_state["attempts"] == 1
        assert audit.prior_state["last_error"] == "bad pdf"

    # Prior epoch must fail the guard after replay
    async with session_factory() as session:
        stale = await job_state.finish(session, job_id, first_claim.epoch, chunk_count=1)
        await session.commit()
    assert stale is False


async def test_replay_rejects_active_job(
    session_factory: async_sessionmaker[AsyncSession],
    make_job: Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]],
) -> None:
    _, job_id = await make_job(status="processing", attempts=1, lease_epoch=1)

    async with session_factory() as session:
        replayed = await job_state.replay(session, job_id, operator="admin-1", reason="should fail")
        await session.commit()

    assert replayed is False
