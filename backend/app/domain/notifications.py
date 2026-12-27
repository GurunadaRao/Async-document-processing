"""Who is told about what (docs/spec.md section 6). No I/O."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class Kind(StrEnum):
    SUBMITTED = "submitted"
    STARTED = "started"
    RESOLVED = "resolved"
    DISPUTED = "disputed"
    ASSIGNED = "assigned"
    ESCALATED = "escalated"


@dataclass(frozen=True)
class Audience:
    reporters: bool = False
    # The department's head, or the commissioner where there is none (also for Unassigned).
    department_head: bool = False
    commissioner: bool = False


AUDIENCE = {
    Kind.SUBMITTED: Audience(reporters=True),
    Kind.STARTED: Audience(reporters=True),
    Kind.RESOLVED: Audience(reporters=True),
    Kind.DISPUTED: Audience(reporters=True, department_head=True),
    Kind.ASSIGNED: Audience(department_head=True),
}
# Who hears of an escalation depends on the level reached.
ESCALATION_AUDIENCE = {1: Audience(department_head=True), 2: Audience(commissioner=True)}


@dataclass(frozen=True)
class Notification:
    """Carries the tracking ID and what happened, never complaint text."""

    id: int
    kind: str
    case_id: UUID
    tracking_id: str
    created_at: datetime
    read_at: datetime | None
