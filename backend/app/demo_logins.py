"""Make one email and password login for each role: `uv run python -m app.demo_logins`.

The password is typed here and stored only by Firebase. Running it again resets the password.
The accounts are marked as verified, which is what lets them in: an account someone makes for
themselves through Firebase is not.

Department head, commissioner and admin need an authenticator app before they get the role, so
the command ends by saying what to do for those.
"""

import asyncio
import getpass
import logging
import sys

from app.adapters.db import engine
from app.adapters.firebase import FirebaseIdentity, is_configured
from app.config import get_settings
from app.domain.policy import Role, needs_second_factor
from app.services.roles import set_role

DOMAIN = "nagarsethu.test"  # .test is never a real mailbox
DEPARTMENT = "Water"
LOGINS = (
    ("citizen", Role.CITIZEN, None),
    ("officer", Role.DEPT_OFFICER, DEPARTMENT),
    ("head", Role.DEPT_HEAD, DEPARTMENT),
    ("commissioner", Role.COMMISSIONER, None),
    ("admin", Role.ADMIN, None),
)
MIN_PASSWORD = 6  # Firebase refuses shorter ones


async def create(identity: FirebaseIdentity, password: str) -> list[str]:
    """Returns what is left to do by hand."""
    left = []
    database = engine()
    for name, role, department in LOGINS:
        email = f"{name}@{DOMAIN}"
        identity.ensure_login(email, password)
        try:
            if role is not Role.CITIZEN:
                await set_role(
                    database,
                    identity,
                    actor=f"cli:{getpass.getuser()}",
                    email=email,
                    role=role,
                    department=department,
                )
        except ValueError:
            if not needs_second_factor(role):
                raise
            option = f" --department {department}" if department else ""
            left.append(
                f"{email}: sign in, set up the Authenticator app page, then run\n"
                f"    uv run python -m app.set_role {email} {role.value}{option}"
            )
        print(f"{email}  ready")
    await database.dispose()
    return left


def main() -> None:
    cfg = get_settings()
    if not is_configured(cfg):
        sys.exit("Firebase credentials are not configured")
    password = getpass.getpass("Password for the five demo logins: ")
    if len(password) < MIN_PASSWORD or password != getpass.getpass("Again: "):
        sys.exit(f"the passwords must match and have at least {MIN_PASSWORD} characters")
    logging.basicConfig(level=logging.WARNING)
    for line in asyncio.run(create(FirebaseIdentity(cfg), password)):
        print(line)


if __name__ == "__main__":
    main()
