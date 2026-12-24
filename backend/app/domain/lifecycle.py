"""Which status changes exist, and what a user can do to a case now (docs/spec.md section 4)."""

from collections.abc import Collection
from dataclasses import dataclass

from app.domain.cases import Case, Status
from app.domain.policy import Action, User, can


@dataclass(frozen=True)
class Transition:
    name: str  # the route name, as listed in allowed_actions
    action: Action
    from_statuses: tuple[Status, ...]
    to: Status
    event: str


START = Transition("start", Action.START, (Status.OPEN,), Status.IN_PROGRESS, "started")
RESOLVE = Transition(
    "resolve", Action.RESOLVE, (Status.OPEN, Status.IN_PROGRESS), Status.RESOLVED, "resolved"
)
APPROVE = Transition(
    "approve", Action.APPROVE_ANSWER, (Status.PENDING_APPROVAL,), Status.RESOLVED, "approved"
)
TRANSITIONS = (START, RESOLVE, APPROVE)


def allowed_actions(
    user: User, case: Case, reporter_uids: Collection[str], *, rated: bool
) -> list[str]:
    names = [
        t.name
        for t in TRANSITIONS
        if case.status in t.from_statuses and can(user, t.action, department=case.department)
    ]
    may_rate = can(user, Action.RATE, reporter_uids=reporter_uids)
    if case.status is Status.RESOLVED and may_rate and not rated:
        names.append("rating")
    return names
