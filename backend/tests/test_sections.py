"""Which screens each role's menu offers."""

from app.domain.policy import Role, User, sections


def offered(role: Role) -> set[str]:
    return {s.value for s in sections(User(uid="u", role=role, department="Water"))}


def test_every_role_gets_the_common_screens() -> None:
    common = {"dashboard", "cases", "new_case", "notifications", "authenticator"}
    for role in Role:
        assert common <= offered(role), role


def test_the_rest_follows_the_role() -> None:
    extra = {
        Role.CITIZEN: set(),
        Role.DEPT_OFFICER: set(),
        Role.JUNIOR_OFFICER: {"approvals"},
        Role.DEPT_HEAD: {"approvals", "escalations"},
        Role.COMMISSIONER: {"approvals", "escalations"},
        Role.ADMIN: {"documents", "precedents"},
    }
    common = offered(Role.CITIZEN)
    for role, expected in extra.items():
        assert offered(role) - common == expected, role
