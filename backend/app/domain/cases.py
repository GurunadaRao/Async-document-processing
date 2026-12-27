"""What a case is, and the rules for a new one. No I/O."""

import secrets
import string
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from math import ceil
from typing import Any
from uuid import UUID

from app.domain.errors import SubmissionLimit

SUBMISSION_LIMIT = 10
SUBMISSION_WINDOW = timedelta(minutes=60)
EXCERPT_CHARS = 80
_TRACKING_ALPHABET = string.ascii_uppercase + string.digits


class CaseType(StrEnum):
    PROBLEM = "problem"
    QUESTION = "question"


class Status(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    PENDING_APPROVAL = "pending_approval"
    RESOLVED = "resolved"


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


PRIORITY_DEADLINE = {
    Priority.CRITICAL: timedelta(hours=4),
    Priority.HIGH: timedelta(hours=12),
    Priority.MEDIUM: timedelta(hours=48),
    Priority.LOW: timedelta(hours=72),
}
QUESTION_DEADLINE = timedelta(hours=48)
DISPUTE_WINDOW = timedelta(days=7)


@dataclass(frozen=True)
class NewReport:
    type: CaseType
    department: str
    ward: str
    description: str
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True)
class Case:
    id: UUID
    tracking_id: str
    type: CaseType
    department: str
    priority: Priority
    status: Status
    ward: str
    deadline_at: datetime
    escalation_level: int
    draft_answer: str | None
    draft_citations: Any
    resolution: str | None
    created_at: datetime
    clock_started_at: datetime  # creation, or the dispute: deadlines count from here
    resolved_at: datetime | None


@dataclass(frozen=True)
class Report:
    id: UUID
    ward: str | None
    reporter_uid: str
    description: str
    latitude: float | None
    longitude: float | None
    created_at: datetime
    photo_key: str | None = None  # where the photo is stored; never sent to a browser


@dataclass(frozen=True)
class Rating:
    rating: int
    comment: str | None
    created_at: datetime


@dataclass(frozen=True)
class Dispute:
    reason: str
    created_at: datetime


@dataclass(frozen=True)
class Event:
    actor_uid: str
    action: str
    detail: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class ListedCase:
    """One row of a list. The staff fields are None unless the case is in the caller's scope."""

    id: UUID
    tracking_id: str
    type: CaseType
    department: str
    status: Status
    ward: str
    created_at: datetime
    resolution: str | None
    excerpt: str
    in_scope: bool = False
    priority: Priority | None = None
    deadline_at: datetime | None = None
    overdue: bool | None = None
    escalation_level: int | None = None
    report_count: int | None = None
    clock_started_at: datetime | None = None
    at_risk: bool | None = None


@dataclass(frozen=True)
class CaseCounts:
    by_status: dict[Status, int]
    overdue: int | None  # None for a caller who sees only their own cases
    escalated: int | None


@dataclass(frozen=True)
class Position:
    """Where a page of a newest-first list ended."""

    created_at: datetime
    id: UUID


def initial_status(case_type: CaseType) -> Status:
    return Status.OPEN if case_type is CaseType.PROBLEM else Status.PENDING_APPROVAL


def initial_deadline(case_type: CaseType, created_at: datetime) -> datetime:
    if case_type is CaseType.QUESTION:
        return created_at + QUESTION_DEADLINE
    return created_at + PRIORITY_DEADLINE[Priority.MEDIUM]


def deadline_for(priority: Priority, clock_started_at: datetime) -> datetime:
    """Problem cases only; a question's deadline does not depend on priority."""
    return clock_started_at + PRIORITY_DEADLINE[priority]


def can_dispute(case: Case, *, disputed: bool, now: datetime) -> bool:
    """Whether the case itself still takes a dispute; who may send one is the policy's question."""
    return (
        case.type is CaseType.PROBLEM
        and case.status is Status.RESOLVED
        and not disputed
        and case.resolved_at is not None
        and now - case.resolved_at <= DISPUTE_WINDOW
    )


def is_overdue(case: Case, now: datetime) -> bool:
    return case.status is not Status.RESOLVED and case.deadline_at < now


def new_tracking_id(now: datetime) -> str:
    suffix = "".join(secrets.choice(_TRACKING_ALPHABET) for _ in range(6))
    return f"CMP-{now:%Y%m%d}-{suffix}"


def check_submission_limit(recent: Sequence[datetime], now: datetime) -> None:
    """`recent` holds the times of the user's reports inside the window, oldest first."""
    if len(recent) >= SUBMISSION_LIMIT:
        frees_at = recent[-SUBMISSION_LIMIT] + SUBMISSION_WINDOW
        raise SubmissionLimit(retry_after=max(1, ceil((frees_at - now).total_seconds())))


# Prediction and escalation (spec section 5): fixed rules, not a trained model.
BUSY_DEPARTMENT = 10  # unresolved problem cases
ESCALATE_BEFORE = timedelta(minutes=60)  # level 1, at the latest
ESCALATE_AFTER = timedelta(minutes=60)  # level 2


def is_at_risk(
    case_type: CaseType,
    status: Status,
    clock_started_at: datetime,
    deadline_at: datetime,
    open_in_department: int,
    now: datetime,
) -> bool:
    """Likely to miss its deadline. A case already past it is overdue, not at risk."""
    if case_type is not CaseType.PROBLEM or status is Status.RESOLVED or now >= deadline_at:
        return False
    total, left = deadline_at - clock_started_at, deadline_at - now
    if left <= total / 4:
        return True
    return left <= total / 2 and (status is Status.OPEN or open_in_department >= BUSY_DEPARTMENT)


def next_escalation(
    level: int, *, at_risk: bool, deadline_at: datetime, now: datetime
) -> int | None:
    """The level an unresolved problem case should move to now, if any. Never skips one."""
    if level == 0 and (at_risk or now >= deadline_at - ESCALATE_BEFORE):
        return 1
    if level == 1 and now >= deadline_at + ESCALATE_AFTER:
        return 2
    return None
