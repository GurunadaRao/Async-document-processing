"""Rules a verified sign-in must pass (docs/design.md section 6). No I/O."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain.departments import DEPARTMENTS
from app.domain.errors import (
    EmailUnverified,
    ProviderNotAllowed,
    SecondFactorRequired,
    SignInTooOld,
)
from app.domain.policy import Role, User, needs_second_factor

ALLOWED_PROVIDERS = frozenset({"google.com", "password"})
SECOND_FACTOR = "totp"
RECENT_SIGN_IN = timedelta(hours=1)


@dataclass(frozen=True)
class VerifiedToken:
    """What a token says, once its signature and revocation status are checked."""

    uid: str
    email: str | None
    email_verified: bool
    provider: str | None
    second_factor: str | None
    signed_in_at: datetime
    role: str | None = None
    department: str | None = None


def check_sign_in(token: VerifiedToken) -> None:
    if token.provider not in ALLOWED_PROVIDERS:
        raise ProviderNotAllowed
    if not token.email_verified:
        raise EmailUnverified


def user_from_token(token: VerifiedToken) -> User:
    check_sign_in(token)
    try:
        role = Role(token.role or Role.CITIZEN)
    except ValueError:
        role = Role.CITIZEN
    if needs_second_factor(role) and token.second_factor != SECOND_FACTOR:
        raise SecondFactorRequired
    return User(
        uid=token.uid,
        email=token.email,
        role=role,
        department=token.department if token.department in DEPARTMENTS else None,
        signed_in_at=token.signed_in_at,
    )


def require_recent_sign_in(signed_in_at: datetime | None, now: datetime) -> None:
    if signed_in_at is None or now - signed_in_at >= RECENT_SIGN_IN:
        raise SignInTooOld
