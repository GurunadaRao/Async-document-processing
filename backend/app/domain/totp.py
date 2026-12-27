"""Authenticator-app codes (RFC 6238: SHA-1, 6 digits, 30 seconds). No I/O."""

import base64
import hashlib
import hmac
import secrets
import struct
from datetime import datetime, timedelta
from urllib.parse import quote

STEP_SECONDS = 30
MAX_FAILURES = 5  # wrong codes in a row before the account waits
LOCKOUT = timedelta(minutes=15)
SESSION_LIFE = timedelta(hours=12)  # then a signed-in browser is asked for a code again


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    digest = hmac.digest(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1)
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def matching_step(secret: str, code: str, now: datetime, last_step: int) -> int | None:
    """The time step the code belongs to, allowing one step of clock drift either way.

    A step at or before `last_step` never matches, so a code works once.
    """
    current = int(now.timestamp()) // STEP_SECONDS
    for step in (current - 1, current, current + 1):
        if step > last_step and hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            return step
    return None


def setup_uri(secret: str, account: str) -> str:
    """What an authenticator app on the same device opens."""
    return f"otpauth://totp/NagarSethu:{quote(account)}?secret={secret}&issuer=NagarSethu"
