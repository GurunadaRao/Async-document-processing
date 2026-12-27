"""Who may do what. Every route asks this module; no route compares roles itself."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    CITIZEN = "citizen"
    JUNIOR_OFFICER = "junior_officer"
    DEPT_OFFICER = "dept_officer"
    DEPT_HEAD = "dept_head"
    COMMISSIONER = "commissioner"
    ADMIN = "admin"  # manages documents; has no access to other people's cases


DEPARTMENT_ROLES = frozenset({Role.JUNIOR_OFFICER, Role.DEPT_OFFICER, Role.DEPT_HEAD})


class Action(StrEnum):
    SUBMIT = "submit"
    VIEW = "view"
    APPROVE_ANSWER = "approve_answer"
    ASSIST = "assist"
    START = "start"
    RESOLVE = "resolve"
    SET_PRIORITY = "set_priority"
    REASSIGN = "reassign"
    SPLIT = "split"
    RATE = "rate"
    DISPUTE = "dispute"
    MANAGE_DOCUMENTS = "manage_documents"


class View(StrEnum):
    STAFF = "staff"
    CITIZEN = "citizen"


_OFFICERS = frozenset({Role.DEPT_OFFICER, Role.DEPT_HEAD, Role.COMMISSIONER})
_APPROVERS = frozenset({Role.JUNIOR_OFFICER, Role.DEPT_HEAD, Role.COMMISSIONER})

# Actions that depend on the caller's role. Every role is listed by name, never "all roles".
_ROLE_ACTIONS: dict[Action, frozenset[Role]] = {
    Action.APPROVE_ANSWER: _APPROVERS,
    Action.ASSIST: _OFFICERS,
    Action.START: _OFFICERS,
    Action.RESOLVE: _OFFICERS,
    Action.SET_PRIORITY: _OFFICERS,
    Action.REASSIGN: frozenset({Role.COMMISSIONER}),
    Action.SPLIT: frozenset({Role.COMMISSIONER}),
}
_REPORTER_ACTIONS = frozenset({Action.RATE, Action.DISPUTE})
_SECOND_FACTOR_ROLES = frozenset({Role.ADMIN, Role.DEPT_HEAD, Role.COMMISSIONER})


@dataclass(frozen=True)
class User:
    uid: str
    email: str | None = None
    role: Role = Role.CITIZEN
    department: str | None = None
    signed_in_at: datetime | None = None


def needs_second_factor(role: Role) -> bool:
    return role in _SECOND_FACTOR_ROLES


def _in_scope(user: User, department: str) -> bool:
    if user.role is Role.COMMISSIONER:
        return True
    return user.role in DEPARTMENT_ROLES and user.department == department


def view_as(user: User, department: str, reporter_uids: Collection[str]) -> View | None:
    if _in_scope(user, department):
        return View.STAFF
    return View.CITIZEN if user.uid in reporter_uids else None


def can(
    user: User, action: Action, *, department: str = "", reporter_uids: Collection[str] = ()
) -> bool:
    if action is Action.SUBMIT:
        return True
    if action is Action.MANAGE_DOCUMENTS:
        return user.role is Role.ADMIN
    if action is Action.VIEW:
        return view_as(user, department, reporter_uids) is not None
    if action in _REPORTER_ACTIONS:
        return user.uid in reporter_uids
    return user.role in _ROLE_ACTIONS.get(action, frozenset()) and _in_scope(user, department)


class Section(StrEnum):
    """A screen of the website. The list is for the menu; every route still checks for itself."""

    DASHBOARD = "dashboard"
    CASES = "cases"
    NEW_CASE = "new_case"
    APPROVALS = "approvals"
    ESCALATIONS = "escalations"
    DOCUMENTS = "documents"
    PRECEDENTS = "precedents"
    NOTIFICATIONS = "notifications"
    AUTHENTICATOR = "authenticator"


# Who receives escalated cases (docs/spec.md section 5).
_ESCALATION_ROLES = frozenset({Role.DEPT_HEAD, Role.COMMISSIONER})


def sections(user: User) -> list[Section]:
    """The screens this user's menu offers, in order."""
    allowed = {
        Section.APPROVALS: user.role in _APPROVERS,
        Section.ESCALATIONS: user.role in _ESCALATION_ROLES,
        Section.DOCUMENTS: can(user, Action.MANAGE_DOCUMENTS),
        Section.PRECEDENTS: can(user, Action.MANAGE_DOCUMENTS),
    }
    return [section for section in Section if allowed.get(section, True)]


class ScopeKind(StrEnum):
    ALL = "all"
    DEPARTMENT_AND_OWN = "department_and_own"
    OWN = "own"


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind
    department: str | None = None


def case_scope(user: User) -> Scope:
    """Which cases a list may contain."""
    if user.role is Role.COMMISSIONER:
        return Scope(ScopeKind.ALL)
    if user.role in DEPARTMENT_ROLES and user.department:
        return Scope(ScopeKind.DEPARTMENT_AND_OWN, user.department)
    return Scope(ScopeKind.OWN)
