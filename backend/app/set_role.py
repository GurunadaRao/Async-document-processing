"""Assign a role from the server's shell: `uv run python -m app.set_role EMAIL ROLE`.

Deliberately not an HTTP route, so there is no admin token to steal.
"""

import argparse
import getpass
import logging

from firebase_admin import auth as fb_auth

from app.firebase import firebase_app, is_configured
from app.policy import DEPARTMENT_ROLES, Role

logger = logging.getLogger("set_role")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("role", type=Role, choices=list(Role))
    parser.add_argument("--department")
    args = parser.parse_args()
    if args.role in DEPARTMENT_ROLES and not args.department:
        parser.error(f"{args.role} requires --department")
    if not is_configured():
        parser.error("Firebase credentials are not configured")

    logging.basicConfig(level=logging.INFO)
    app = firebase_app()
    uid = fb_auth.get_user_by_email(args.email, app=app).uid
    claims = {"role": args.role.value}
    if args.role in DEPARTMENT_ROLES:
        claims["department"] = args.department
    fb_auth.set_custom_user_claims(uid, claims, app=app)
    fb_auth.revoke_refresh_tokens(uid, app=app)
    logger.info("%s set %s to %s", getpass.getuser(), uid, claims)


if __name__ == "__main__":
    main()
