"""Assign a role from the server's shell: `uv run python -m app.set_role EMAIL ROLE`.

Deliberately not an HTTP route, so there is no admin token to steal.
"""

import argparse
import asyncio
import getpass
import logging

from app.adapters.db import engine
from app.adapters.firebase import FirebaseIdentity, is_configured
from app.config import get_settings
from app.domain.departments import DEPARTMENTS
from app.domain.policy import Role
from app.services.roles import set_role


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("role", type=Role, choices=list(Role))
    parser.add_argument("--department", choices=DEPARTMENTS)
    args = parser.parse_args()
    cfg = get_settings()
    if not is_configured(cfg):
        parser.error("Firebase credentials are not configured")

    logging.basicConfig(level=logging.INFO)
    try:
        uid = asyncio.run(
            set_role(
                engine(),
                FirebaseIdentity(cfg),
                actor=f"cli:{getpass.getuser()}",
                email=args.email,
                role=args.role,
                department=args.department,
            )
        )
    except ValueError as exc:
        parser.error(str(exc))
    logging.getLogger("set_role").info("%s is now %s", uid, args.role.value)


if __name__ == "__main__":
    main()
