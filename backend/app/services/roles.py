"""Use case: give a user a role."""

from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters import staff_repo
from app.domain.departments import DEPARTMENTS
from app.domain.policy import DEPARTMENT_ROLES, Role, needs_second_factor


class Identity(Protocol):
    def uid_for(self, email: str) -> str: ...
    def has_second_factor(self, uid: str) -> bool: ...
    def set_claims(self, uid: str, claims: dict[str, str]) -> None: ...


async def set_role(
    engine: AsyncEngine,
    identity: Identity,
    *,
    actor: str,
    email: str,
    role: Role,
    department: str | None = None,
) -> str:
    if role in DEPARTMENT_ROLES:
        if department not in DEPARTMENTS:
            raise ValueError(f"{role} needs a department: {', '.join(DEPARTMENTS)}")
    else:
        department = None

    uid = identity.uid_for(email)
    claims = {"role": role.value}
    if department:
        claims["department"] = department

    # Claim only after the event is written; a failed commit is fixed by running again.
    async with engine.begin() as conn:
        if needs_second_factor(role) and not (
            identity.has_second_factor(uid) or await staff_repo.has_authenticator(conn, uid)
        ):
            raise ValueError(f"{role} needs an authenticator app enrolled on the account first")
        await staff_repo.record_role_change(conn, actor, uid, role.value, department)
        if role is Role.CITIZEN:
            await staff_repo.delete_staff(conn, uid)
        else:
            await staff_repo.save_staff(conn, uid, role.value, department)
        identity.set_claims(uid, claims)
    return uid
