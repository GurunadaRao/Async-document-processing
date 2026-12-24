"""Who may do what with a case. Every case route asks `can`; no route checks roles itself."""

from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    CITIZEN = "citizen"
    JUNIOR_OFFICER = "junior_officer"
    DEPT_OFFICER = "dept_officer"
    DEPT_HEAD = "dept_head"
    COMMISSIONER = "commissioner"


DEPARTMENT_ROLES = frozenset({Role.JUNIOR_OFFICER, Role.DEPT_OFFICER, Role.DEPT_HEAD})


class Action(StrEnum):
    VIEW = "view"
    APPROVE_ANSWER = "approve_answer"
    ASSIST = "assist"
    RESOLVE = "resolve"
    FEEDBACK = "feedback"


_ALLOWED: dict[Action, frozenset[Role]] = {
    Action.VIEW: frozenset(Role),
    Action.APPROVE_ANSWER: frozenset({Role.JUNIOR_OFFICER, Role.DEPT_HEAD, Role.COMMISSIONER}),
    Action.ASSIST: frozenset({Role.DEPT_OFFICER, Role.DEPT_HEAD, Role.COMMISSIONER}),
    Action.RESOLVE: frozenset({Role.DEPT_OFFICER, Role.DEPT_HEAD, Role.COMMISSIONER}),
    Action.FEEDBACK: frozenset({Role.CITIZEN}),
}


@dataclass(frozen=True)
class User:
    uid: str
    email: str | None = None
    role: Role = Role.CITIZEN
    department: str | None = None


def can(user: User, action: Action, *, department: str, reporter_uids: Collection[str]) -> bool:
    if user.role not in _ALLOWED[action]:
        return False
    if user.role is Role.CITIZEN:
        return user.uid in reporter_uids
    if user.role in DEPARTMENT_ROLES:
        # A department role with no department gets nothing.
        return user.department is not None and user.department == department
    return True
