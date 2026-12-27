"""Add an encryption key for authenticator secrets to `.env`: `uv run python -m app.totp_key`."""

import sys
from pathlib import Path

from app.adapters.secret_box import new_key
from app.config import get_settings

ENV = Path(__file__).resolve().parents[2] / ".env"


def main() -> None:
    if get_settings().totp_encryption_key:
        sys.stdout.write("TOTP_ENCRYPTION_KEY is already set; nothing changed\n")
        return
    old = ENV.read_bytes() if ENV.exists() else b""
    lines = [line for line in old.splitlines() if not line.startswith(b"TOTP_ENCRYPTION_KEY=")]
    lines.append(f"TOTP_ENCRYPTION_KEY={new_key()}".encode())
    ENV.write_bytes(b"\n".join(lines) + b"\n")
    sys.stdout.write("TOTP_ENCRYPTION_KEY added to .env; restart the API\n")


if __name__ == "__main__":
    main()
