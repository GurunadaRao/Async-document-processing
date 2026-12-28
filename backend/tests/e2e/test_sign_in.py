"""End to end: a real API process, PostgreSQL, the Firebase Auth emulator and the role command.

Run from the repository root (needs Java and firebase-tools):

    firebase emulators:exec --only auth --project demo-vmax "cd backend && uv run pytest tests/e2e"

Emulator tokens are unsigned, so signature checks are covered by tests/test_auth.py instead.
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

EMULATOR = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "")
DATABASE = os.environ.get("TEST_DATABASE_URL", "")
PROJECT = "demo-vmax"
BACKEND = Path(__file__).resolve().parents[2]
TOOLKIT = f"http://{EMULATOR}/identitytoolkit.googleapis.com/v1"

pytestmark = pytest.mark.skipif(
    not (EMULATOR and DATABASE), reason="needs the Auth emulator and TEST_DATABASE_URL"
)

ENV = os.environ | {
    "FIREBASE_PROJECT_ID": PROJECT,
    "FIREBASE_CREDENTIALS_PATH": "",  # never the real key from .env
    "GOOGLE_APPLICATION_CREDENTIALS": "",
    "AUTH_EMULATOR_ENABLED": "true",
    "VMAX_DATABASE_URL": DATABASE,
}


@dataclass
class Api:
    client: httpx.Client
    log: Path

    def call(self, token: str, method: str = "GET", path: str = "/v1/auth/me") -> tuple[int, dict]:
        headers = {"Authorization": f"Bearer {token}"}
        response = self.client.request(method, path, headers=headers)
        return response.status_code, response.json() if response.content else {}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.set_main_option("sqlalchemy.url", DATABASE)
    command.upgrade(config, "head")

    port = free_port()
    log = tmp_path_factory.mktemp("api") / "api.log"
    with log.open("w") as output:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
            cwd=BACKEND,
            env=ENV,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
                for _ in range(100):
                    try:
                        client.get("/healthz").raise_for_status()
                        break
                    except httpx.TransportError:
                        time.sleep(0.2)
                else:
                    pytest.fail(log.read_text())
                yield Api(client, log)
        finally:
            server.terminate()
            server.wait(timeout=15)


def emulator(path: str, body: dict, *, admin: bool = False) -> dict:
    headers = {"Authorization": "Bearer owner"} if admin else {}
    response = httpx.post(f"{TOOLKIT}/{path}?key=fake", json=body, headers=headers, timeout=30)
    response.raise_for_status()
    return dict(response.json())


def google_sign_in(email: str, *, verified: bool = True) -> dict:
    identity = {"sub": email, "email": email, "email_verified": verified}
    return emulator(
        "accounts:signInWithIdp",
        {
            "postBody": urlencode({"id_token": json.dumps(identity), "providerId": "google.com"}),
            "requestUri": "http://localhost",
            "returnSecureToken": True,
        },
    )


def new_email() -> str:
    return f"{uuid.uuid4().hex[:12]}@example.com"


def update_account(uid: str, **changes: object) -> None:
    path = f"projects/{PROJECT}/accounts:update"
    emulator(path, {"localId": uid, **changes}, admin=True)


def set_role(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "app.set_role", *args],
        cwd=BACKEND,
        env=ENV,
        capture_output=True,
        text=True,
        timeout=60,
    )


def query(sql: str, **params: object) -> list[tuple]:
    async def run() -> list[tuple]:
        engine = create_async_engine(DATABASE)
        async with engine.connect() as conn:
            found = [tuple(row) for row in await conn.execute(text(sql), params)]
        await engine.dispose()
        return found

    return asyncio.run(run())


def next_second() -> None:
    time.sleep(1.1)  # Firebase revocation times are whole seconds


def test_citizen_signs_in_with_google_and_signs_out_everywhere(api: Api) -> None:
    email = new_email()
    first, second = google_sign_in(email), google_sign_in(email)
    status, me = api.call(first["idToken"])
    assert (status, me["email"], me["role"]) == (200, email, "citizen")

    next_second()
    assert api.call(first["idToken"], "POST", "/v1/auth/logout")[0] == 204
    for session in (first, second):  # every device, not just the one that asked
        assert api.call(session["idToken"])[0] == 401

    assert api.call(google_sign_in(email)["idToken"])[0] == 200


def test_a_password_account_needs_a_verified_email(api: Api) -> None:
    body = {"email": new_email(), "password": uuid.uuid4().hex, "returnSecureToken": True}
    account = emulator("accounts:signUp", body)  # what anyone can do for themselves
    status, response = api.call(emulator("accounts:signInWithPassword", body)["idToken"])
    assert (status, response["error"]["code"]) == (403, "email_unverified")

    update_account(account["localId"], emailVerified=True)  # what app.demo_logins does
    assert api.call(emulator("accounts:signInWithPassword", body)["idToken"])[0] == 200


def test_unverified_email_is_refused(api: Api) -> None:
    token = google_sign_in(new_email(), verified=False)["idToken"]
    status, response = api.call(token)
    assert (status, response["error"]["code"]) == (403, "email_unverified")


def test_disabled_and_deleted_accounts_are_locked_out(api: Api) -> None:
    disabled, deleted = google_sign_in(new_email()), google_sign_in(new_email())
    assert api.call(disabled["idToken"])[0] == 200
    update_account(disabled["localId"], disableUser=True)
    assert api.call(disabled["idToken"])[0] == 401
    emulator(f"projects/{PROJECT}/accounts:delete", {"localId": deleted["localId"]}, admin=True)
    assert api.call(deleted["idToken"])[0] == 401


def test_role_command_takes_effect_at_once(api: Api) -> None:
    email = new_email()
    before = google_sign_in(email)
    assert api.call(before["idToken"])[1]["role"] == "citizen"
    next_second()

    done = set_role(email, "dept_officer", "--department", "Water")
    assert done.returncode == 0, done.stderr
    assert api.call(before["idToken"])[0] == 401  # the old token is dead

    token = google_sign_in(email)["idToken"]
    _, me = api.call(token)
    assert (me["role"], me["department"]) == ("dept_officer", "Water")
    uid = before["localId"]
    assert query("SELECT role, department FROM staff WHERE uid = :uid", uid=uid) == [
        ("dept_officer", "Water")
    ]
    events = "SELECT count(*) FROM case_events WHERE detail->>'target' = :uid"
    assert query(events, uid=uid) == [(1,)]

    next_second()
    assert set_role(email, "citizen").returncode == 0
    assert api.call(token)[0] == 401
    assert api.call(google_sign_in(email)["idToken"])[1]["role"] == "citizen"
    assert query("SELECT uid FROM staff WHERE uid = :uid", uid=uid) == []


def test_privileged_role_needs_an_authenticator(api: Api) -> None:
    email = new_email()
    uid = google_sign_in(email)["localId"]
    refused = set_role(email, "commissioner")
    assert refused.returncode != 0 and "authenticator" in refused.stderr
    assert query("SELECT uid FROM staff WHERE uid = :uid", uid=uid) == []

    # Even if the claim got there some other way, a sign-in without a code is refused.
    update_account(uid, customAttributes=json.dumps({"role": "commissioner"}))
    status, response = api.call(google_sign_in(email)["idToken"])
    assert (status, response["error"]["code"]) == (403, "second_factor_required")


def test_unknown_account_gets_a_clear_message(api: Api) -> None:
    result = set_role(new_email(), "dept_officer", "--department", "Water")
    assert result.returncode != 0
    assert "sign in once first" in result.stderr and "Traceback" not in result.stderr


def test_server_log_holds_no_token_or_email(api: Api) -> None:
    email = new_email()
    token = google_sign_in(email)["idToken"]
    api.call(token)
    api.call("garbage-token")
    log = api.log.read_text()
    assert "/v1/auth/me" in log
    assert token not in log and email not in log and "garbage-token" not in log


def test_a_report_is_listed_for_its_reporter_only(api: Api) -> None:
    mine, other = (google_sign_in(new_email())["idToken"] for _ in range(2))
    report = {"type": "problem", "department": "Water", "ward": "Ward 4", "description": "Leak"}
    headers = {"Authorization": f"Bearer {mine}", "Idempotency-Key": str(uuid.uuid4())}
    created = api.client.post("/v1/cases", json=report, headers=headers)
    assert created.status_code == 201
    case = created.json()["id"]
    assert [c["id"] for c in api.call(mine, path="/v1/cases")[1]["items"]] == [case]
    assert api.call(other, path="/v1/cases")[1]["items"] == []
    assert api.call(other, path=f"/v1/cases/{case}")[0] == 404


def test_an_officer_resolves_and_the_reporter_rates(api: Api) -> None:
    citizen = google_sign_in(new_email())["idToken"]
    email = new_email()
    google_sign_in(email)
    assert set_role(email, "dept_officer", "--department", "Water").returncode == 0
    next_second()
    officer = google_sign_in(email)["idToken"]

    def post(token: str, path: str, body: dict | None = None, **extra: str) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}", **extra}
        return api.client.post(f"/v1/cases{path}", json=body, headers=headers)

    report = {"type": "problem", "department": "Water", "ward": "Ward 4", "description": "Leak"}
    case = post(citizen, "", report, **{"Idempotency-Key": str(uuid.uuid4())}).json()["id"]
    assert post(officer, f"/{case}/start").json()["status"] == "in_progress"
    done = post(officer, f"/{case}/resolve", {"resolution": "Fixed"})
    assert done.json()["status"] == "resolved"
    assert post(citizen, f"/{case}/rating", {"rating": 5}).status_code == 201
