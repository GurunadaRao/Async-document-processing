"""Switch on authenticator-app codes for the Firebase project: `uv run python -m app.enable_totp`

Needs the project upgraded to Identity Platform and a service account key. There is no console
toggle. This replaces the project's multi-factor settings, including any SMS factor.
"""

import sys

import httpx

from app.adapters.firebase import firebase_app, is_configured
from app.config import get_settings

ADMIN_API = "https://identitytoolkit.googleapis.com/admin/v2/projects"
BODY = {
    "mfa": {
        "providerConfigs": [
            {"state": "ENABLED", "totpProviderConfig": {"adjacentIntervals": 1}},
        ]
    }
}


def main() -> int:
    cfg = get_settings()
    if cfg.firebase_auth_emulator_host or not is_configured(cfg):
        sys.stderr.write("set FIREBASE_CREDENTIALS_PATH and leave the emulator settings unset\n")
        return 1
    token = firebase_app(cfg).credential.get_access_token().access_token
    response = httpx.patch(
        f"{ADMIN_API}/{cfg.firebase_project_id}/config",
        params={"updateMask": "mfa"},
        headers={
            "Authorization": f"Bearer {token}",
            "X-Goog-User-Project": cfg.firebase_project_id,
        },
        json=BODY,
        timeout=30,
    )
    if response.is_error:
        message = response.json().get("error", {}).get("message", "")
        sys.stderr.write(f"not enabled: {response.status_code} {message}\n")
        return 1
    sys.stdout.write(f"authenticator codes enabled for {cfg.firebase_project_id}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
