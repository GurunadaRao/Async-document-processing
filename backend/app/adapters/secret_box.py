"""Encrypts authenticator secrets, so a copy of the database alone cannot make codes."""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


def new_key() -> str:
    return base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=256)).decode()


class SecretBox:
    def __init__(self, key: str) -> None:
        self._aes = AESGCM(base64.urlsafe_b64decode(key))  # a bad key stops the start-up

    def seal(self, secret: str, owner: str) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._aes.encrypt(nonce, secret.encode(), owner.encode())

    def open(self, sealed: bytes, owner: str) -> str:
        """Fails if the row was moved to another owner."""
        nonce, body = sealed[:NONCE_BYTES], sealed[NONCE_BYTES:]
        return self._aes.decrypt(nonce, body, owner.encode()).decode()
