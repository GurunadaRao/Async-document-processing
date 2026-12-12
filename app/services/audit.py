"""Append-only administrative audit records.

The audit row is written by replay inside the same transaction as the job reset
so prior state survives even though attempts and error fields are cleared.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def record_audit(
    session: AsyncSession,
    *,
    action: str,
    job_id: uuid.UUID,
    operator: str,
    reason: str,
    prior_state: dict[str, Any],
) -> AuditLog:
    """Append an AuditLog entry to the current session."""
    entry = AuditLog(
        action=action,
        job_id=job_id,
        operator=operator,
        reason=reason,
        prior_state=prior_state,
    )
    session.add(entry)
    return entry
