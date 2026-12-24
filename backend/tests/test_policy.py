"""The role table of docs/spec.md section 2, for the roles that exist today."""

import pytest

from app.domain.policy import Action, Role, ScopeKind, User, View, can, case_scope, view_as

REPORTERS = {"owner"}
OFFICER_WORK = {Action.ASSIST, Action.START, Action.RESOLVE, Action.SET_PRIORITY}
EXPECTED = {
    Role.CITIZEN: {Action.SUBMIT},
    Role.JUNIOR_OFFICER: {Action.SUBMIT, Action.VIEW, Action.APPROVE_ANSWER},
    Role.DEPT_OFFICER: {Action.SUBMIT, Action.VIEW} | OFFICER_WORK,
    Role.DEPT_HEAD: {Action.SUBMIT, Action.VIEW, Action.APPROVE_ANSWER} | OFFICER_WORK,
    Role.COMMISSIONER: {Action.SUBMIT, Action.VIEW, Action.APPROVE_ANSWER, Action.REASSIGN,
                        Action.SPLIT} | OFFICER_WORK,
    Role.ADMIN: {Action.SUBMIT, Action.MANAGE_DOCUMENTS},
}  # fmt: skip


def allowed(user: User, department: str = "Water") -> set[Action]:
    return {a for a in Action if can(user, a, department=department, reporter_uids=REPORTERS)}


@pytest.mark.parametrize("role", list(Role))
def test_role_table_for_someone_elses_case(role: Role) -> None:
    assert allowed(User(uid="x", role=role, department="Water")) == EXPECTED[role]


@pytest.mark.parametrize("role", [Role.JUNIOR_OFFICER, Role.DEPT_OFFICER, Role.DEPT_HEAD])
def test_department_roles_stay_in_their_department(role: Role) -> None:
    for department in ("Roads", None):
        assert allowed(User(uid="x", role=role, department=department)) == {Action.SUBMIT}


@pytest.mark.parametrize("role", list(Role))
def test_any_reporter_may_view_rate_and_dispute(role: Role) -> None:
    owner = User(uid="owner", role=role, department="Roads")
    assert {Action.VIEW, Action.RATE, Action.DISPUTE} <= allowed(owner)


def test_view_and_scope() -> None:
    officer = User(uid="owner", role=Role.DEPT_OFFICER, department="Roads")
    assert view_as(officer, "Water", REPORTERS) is View.CITIZEN
    assert view_as(officer, "Roads", REPORTERS) is View.STAFF
    assert view_as(User(uid="x"), "Water", REPORTERS) is None
    assert case_scope(User(uid="x", role=Role.COMMISSIONER)).kind is ScopeKind.ALL
    assert case_scope(officer).department == "Roads"
    assert case_scope(User(uid="x", role=Role.DEPT_HEAD)).kind is ScopeKind.OWN
