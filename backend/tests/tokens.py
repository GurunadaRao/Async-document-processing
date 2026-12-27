"""Signs tokens the way Google does, with a throwaway key made for each test run.

Only the two network calls are replaced (Google's public certificates and the account lookup).
The signature and claim checks are the real firebase-admin code.
"""

import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

PROJECT = "vmax-test"
KID = "test-key"


def new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def private_pem(key: rsa.RSAPrivateKey) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def certificate_pem(key: rsa.RSAPrivateKey) -> str:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def claims(uid: str = "u1", **overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    base: dict[str, Any] = {
        "iss": f"https://securetoken.google.com/{PROJECT}",
        "aud": PROJECT,
        "sub": uid,
        "iat": now - 5,
        "exp": now + 3600,
        "auth_time": now - 5,
        "email": f"{uid}@example.com",
        "email_verified": True,
        "firebase": {"sign_in_provider": "google.com"},
    }
    return base | overrides


def sign(payload: dict[str, Any], key: rsa.RSAPrivateKey, kid: str = KID) -> str:
    return jwt.encode(payload, private_pem(key), algorithm="RS256", headers={"kid": kid})


@dataclass
class Account:
    """What the revocation check reads from Firebase."""

    disabled: bool = False
    tokens_valid_after_timestamp: int = 0  # milliseconds
    deleted: bool = False


@dataclass
class Accounts:
    by_uid: dict[str, Account] = field(default_factory=dict)

    def get(self, uid: str) -> Account:
        return self.by_uid.setdefault(uid, Account())
