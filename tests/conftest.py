"""Shared async database fixtures for unit and state-machine tests."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from datetime import datetime
from typing import Any

import pytest
from app.config import get_settings
from app.models import AuditLog, Document, Job
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


@pytest.fixture
async def async_engine() -> AsyncIterator[AsyncEngine]:
    """Create a per-test async engine bound to the current event loop."""
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def session_factory(async_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Return an async session maker bound to the test engine."""
    return async_sessionmaker(async_engine, expire_on_commit=False)


@pytest.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Provide an AsyncSession for single-connection tests."""
    async with session_factory() as session:
        yield session


@pytest.fixture
async def make_job(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[Callable[..., Coroutine[Any, Any, tuple[uuid.UUID, uuid.UUID]]]]:
    """Factory fixture that inserts a Document + Job and cleans them up on teardown."""
    created_docs: list[uuid.UUID] = []
    created_jobs: list[uuid.UUID] = []

    async def _create(
        *,
        status: str = "queued",
        attempts: int = 0,
        max_attempts: int = 3,
        lease_epoch: int = 0,
        lease_expires_at: datetime | None = None,
        next_retry_at: datetime | None = None,
        dispatched_at: datetime | None = None,
        last_error: str | None = None,
        error_class: str | None = None,
        stage: str | None = None,
    ) -> tuple[uuid.UUID, uuid.UUID]:
        doc_id = uuid.uuid4()
        job_id = uuid.uuid4()
        async with session_factory() as session:
            doc = Document(
                id=doc_id,
                file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                original_filename="test.pdf",
                content_type="application/pdf",
                size_bytes=1024,
                s3_key=f"uploads/{doc_id}/original",
            )
            job = Job(
                id=job_id,
                document_id=doc_id,
                status=status,
                stage=stage,
                attempts=attempts,
                max_attempts=max_attempts,
                lease_epoch=lease_epoch,
                lease_expires_at=lease_expires_at,
                next_retry_at=next_retry_at,
                dispatched_at=dispatched_at,
                correlation_id=uuid.uuid4(),
                last_error=last_error,
                error_class=error_class,
            )
            session.add_all([doc, job])
            await session.commit()
        created_docs.append(doc_id)
        created_jobs.append(job_id)
        return doc_id, job_id

    try:
        yield _create
    finally:
        if created_docs or created_jobs:
            async with session_factory() as session:
                if created_jobs:
                    await session.execute(delete(AuditLog).where(AuditLog.job_id.in_(created_jobs)))
                if created_docs:
                    await session.execute(delete(Document).where(Document.id.in_(created_docs)))
                await session.commit()
