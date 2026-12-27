"""Which status changes exist, and what a user can do to a case now (docs/spec.md section 4)."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from app.domain.cases import Case, CaseType, Status, can_dispute
from app.domain.notifications import Kind
from app.domain.policy import Action, User, can


@dataclass(frozen=True)
class Transition:
    name: str  # the route name, as listed in allowed_actions
    action: Action
    from_statuses: tuple[Status, ...]
    to: Status
    event: str
    notify: Kind | None


START = Transition(
    "start", Action.START, (Status.OPEN,), Status.IN_PROGRESS, "started", Kind.STARTED
)
RESOLVE = Transition(
    "resolve",
    Action.RESOLVE,
    (Status.OPEN, Status.IN_PROGRESS),
    Status.RESOLVED,
    "resolved",
    Kind.RESOLVED,
)
APPROVE = Transition(
    "approve",
    Action.APPROVE_ANSWER,
    (Status.PENDING_APPROVAL,),
    Status.RESOLVED,
    "approved",
    Kind.RESOLVED,
)
TRANSITIONS = (START, RESOLVE, APPROVE)


def allowed_actions(
    user: User,
    case: Case,
    reporter_uids: Collection[str],
    *,
    rated: bool,
    disputed: bool,
    reports: int,
    has_precedent: bool,
    now: datetime,
) -> list[str]:
    names = [
        t.name
        for t in TRANSITIONS
        if case.status in t.from_statuses and can(user, t.action, department=case.department)
    ]
    unresolved = case.status is not Status.RESOLVED
    if unresolved and case.type is CaseType.PROBLEM:
        if can(user, Action.SET_PRIORITY, department=case.department):
            names.append("priority")
    if unresolved and can(user, Action.REASSIGN, department=case.department):
        names.append("reassign")
    if unresolved and reports > 1 and can(user, Action.SPLIT, department=case.department):
        names.append("split")
    if unresolved and can(user, Action.ASSIST, department=case.department):
        names.append("passages")
    decides = Action.APPROVE_ANSWER if case.type is CaseType.QUESTION else Action.RESOLVE
    if not unresolved and not has_precedent and can(user, decides, department=case.department):
        names.append("precedent")
    if case.status is Status.RESOLVED and not rated:
        if can(user, Action.RATE, reporter_uids=reporter_uids):
            names.append("rating")
    if can_dispute(case, disputed=disputed, now=now):
        if can(user, Action.DISPUTE, reporter_uids=reporter_uids):
            names.append("dispute")
    return names
