import pytest

from app.policy import Action, Role, User, can

CASE = {"department": "Water", "reporter_uids": {"owner"}}


def allowed(role: Role, department: str | None = "Water", uid: str = "x") -> set[Action]:
    user = User(uid=uid, role=role, department=department)
    return {a for a in Action if can(user, a, **CASE)}


def test_citizen_reaches_only_their_own_case() -> None:
    assert allowed(Role.CITIZEN, uid="owner") == {Action.VIEW, Action.FEEDBACK}
    assert allowed(Role.CITIZEN, uid="stranger") == set()


@pytest.mark.parametrize("role", [Role.JUNIOR_OFFICER, Role.DEPT_OFFICER, Role.DEPT_HEAD])
def test_department_roles_stay_in_their_department(role: Role) -> None:
    assert Action.VIEW in allowed(role)
    assert allowed(role, department="Roads") == set()
    assert allowed(role, department=None) == set()


def test_role_actions() -> None:
    assert allowed(Role.JUNIOR_OFFICER) == {Action.VIEW, Action.APPROVE_ANSWER}
    assert allowed(Role.DEPT_OFFICER) == {Action.VIEW, Action.ASSIST, Action.RESOLVE}
    assert allowed(Role.COMMISSIONER, department=None) == set(Action) - {Action.FEEDBACK}
