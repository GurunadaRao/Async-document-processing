"""The whole request path over HTTP, with real token verification (see tokens.py)."""

import base64
import json
import logging
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import firebase_admin
import jwt
import pytest
import tokens
from fastapi import Depends
from fastapi.testclient import TestClient
from firebase_admin import _auth_client, exceptions
from firebase_admin import auth as fb_auth
from google.auth.exceptions import TransportError
from google.oauth2 import id_token

from app.adapters.firebase import APP_NAME, check_emulator_setting
from app.api.auth import require
from app.config import Settings
from app.domain.policy import Action, Role
from app.main import create_app

KEY = tokens.new_key()
TOTP = {"sign_in_provider": "google.com", "sign_in_second_factor": "totp"}


class Server:
    def __init__(self, client: TestClient, accounts: tokens.Accounts) -> None:
        self.client = client
        self.accounts = accounts

    def get(self, token: str, path: str = "/v1/auth/me") -> Any:
        return self.client.get(path, headers={"Authorization": f"Bearer {token}"})

    def outcome(self, token: str, path: str = "/v1/auth/me") -> tuple[int, str]:
        response = self.get(token, path)
        body = response.json()
        return response.status_code, body.get("error", {}).get("code", "ok")


@pytest.fixture(scope="module")
def credentials_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sa") / "service-account.json"
    account = {
        "type": "service_account",
        "project_id": tokens.PROJECT,
        "private_key": tokens.private_pem(KEY),
        "client_email": f"test@{tokens.PROJECT}.iam.gserviceaccount.com",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    path.write_text(json.dumps(account))
    return path


def settings(**values: Any) -> Settings:
    # These tests need no database. Nothing listens on port 1, so one that is tried is
    # unavailable on every machine, whatever runs on the default port.
    values.setdefault("vmax_database_url", "postgresql+asyncpg://none:none@127.0.0.1:1/none")
    return Settings(_env_file=None, **values)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch, credentials_file: Path) -> Iterator[Server]:
    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)
    accounts = tokens.Accounts()

    def get_user(_: object, uid: str) -> tokens.Account:
        account = accounts.get(uid)
        if account.deleted:
            raise fb_auth.UserNotFoundError("gone")
        return account

    def revoke(_: object, uid: str) -> None:
        accounts.get(uid).tokens_valid_after_timestamp = int(time.time() + 1) * 1000

    certificates = {tokens.KID: tokens.certificate_pem(KEY)}
    monkeypatch.setattr(id_token, "_fetch_certs", lambda *_: certificates)
    monkeypatch.setattr(_auth_client.Client, "get_user", get_user)
    monkeypatch.setattr(_auth_client.Client, "revoke_refresh_tokens", revoke)
    app = create_app(
        settings(
            firebase_project_id=tokens.PROJECT, firebase_credentials_path=str(credentials_file)
        )
    )
    yield Server(TestClient(app), accounts)
    if APP_NAME in firebase_admin._apps:  # only made once a token is checked
        firebase_admin.delete_app(firebase_admin.get_app(APP_NAME))


def token(uid: str = "u1", **overrides: Any) -> str:
    return tokens.sign(tokens.claims(uid, **overrides), KEY)


def test_a_google_sign_in_is_accepted(server: Server) -> None:
    response = server.get(token())
    assert response.status_code == 200
    assert response.json() == {
        "uid": "u1",
        "email": "u1@example.com",
        "role": "citizen",
        "department": None,
        "scope": "own",
        "sections": ["dashboard", "cases", "new_case", "notifications", "authenticator"],
    }


def segment(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def tampered() -> str:
    header, _, signature = token().split(".")
    return f"{header}.{segment(tokens.claims('u1', role='commissioner'))}.{signature}"


FORGERIES = {
    "another key": lambda: tokens.sign(tokens.claims(), tokens.new_key()),
    "unknown key id": lambda: tokens.sign(tokens.claims(), KEY, kid="other"),
    "no signature (alg none)": lambda: (
        f"{segment({'alg': 'none', 'kid': tokens.KID})}.{segment(tokens.claims())}."
    ),
    "shared secret (alg HS256)": lambda: jwt.encode(
        tokens.claims(), "x" * 32, algorithm="HS256", headers={"kid": tokens.KID}
    ),
    "edited payload": tampered,
    "expired": lambda: token(exp=int(time.time()) - 60, iat=int(time.time()) - 3700),
    "issued in the future": lambda: token(iat=int(time.time()) + 600),
    "another project's audience": lambda: token(aud="someone-else"),
    "wrong issuer": lambda: token(iss="https://evil.example.com"),
    "empty subject": lambda: token(sub=""),
    "not a token": lambda: "not-a-token",
    "oversized": lambda: "a" * 9000,
}


@pytest.mark.parametrize("forge", FORGERIES.values(), ids=FORGERIES.keys())
def test_forged_and_broken_tokens_are_401(server: Server, forge: Any) -> None:
    response = server.get(forge())
    assert response.status_code == 401
    assert response.json()["error"] == {
        "code": "unauthorized",
        "message": "invalid or missing token",
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("header", [{}, {"Authorization": "Basic dTpw"}, {"Authorization": "x"}])
def test_no_bearer_token_is_401(server: Server, header: dict[str, str]) -> None:
    assert server.client.get("/v1/auth/me", headers=header).status_code == 401


def test_revoked_disabled_and_deleted_accounts_are_401(server: Server) -> None:
    for uid, change in (
        ("revoked", {"tokens_valid_after_timestamp": int(time.time()) * 1000}),
        ("disabled", {"disabled": True}),
        ("deleted", {"deleted": True}),
    ):
        issued = token(uid, iat=int(time.time()) - 60)
        assert server.outcome(issued) == (200, "ok")
        vars(server.accounts.get(uid)).update(change)
        assert server.outcome(issued) == (401, "unauthorized"), uid


def test_logout_revokes_the_token(server: Server) -> None:
    issued = token()
    headers = {"Authorization": f"Bearer {issued}"}
    assert server.client.post("/v1/auth/logout", headers=headers).status_code == 204
    assert server.outcome(issued) == (401, "unauthorized")
    assert server.outcome(token("u2")) == (200, "ok")


def test_password_sign_in_is_allowed(server: Server) -> None:
    issued = token(firebase={"sign_in_provider": "password"})
    assert server.outcome(issued) == (200, "ok")


@pytest.mark.parametrize("provider", ["anonymous", "phone", "custom", None])
def test_other_sign_in_methods_are_refused(server: Server, provider: str | None) -> None:
    issued = token(firebase={"sign_in_provider": provider})
    assert server.outcome(issued) == (403, "provider_not_allowed")


@pytest.mark.parametrize("verified", [False, "true", None])
def test_email_must_be_verified(server: Server, verified: object) -> None:
    assert server.outcome(token(email_verified=verified)) == (403, "email_unverified")


@pytest.mark.parametrize("role", [Role.ADMIN, Role.DEPT_HEAD, Role.COMMISSIONER])
def test_privileged_roles_need_the_authenticator_code(server: Server, role: Role) -> None:
    without = token(role=role.value, department="Water")
    assert server.outcome(without) == (403, "second_factor_required")
    sms = {"sign_in_provider": "google.com", "sign_in_second_factor": "phone"}
    assert server.outcome(token(role=role.value, firebase=sms))[0] == 403
    assert server.outcome(token(role=role.value, firebase=TOTP)) == (200, "ok")


@pytest.mark.parametrize("role", [Role.CITIZEN, Role.JUNIOR_OFFICER, Role.DEPT_OFFICER])
def test_other_roles_do_not(server: Server, role: Role) -> None:
    assert server.get(token(role=role.value, department="Water")).json()["role"] == role.value


def test_unknown_role_and_department_are_dropped(server: Server) -> None:
    body = server.get(token(role="root", department="Unassigned")).json()
    assert (body["role"], body["department"]) == ("citizen", None)


def test_admin_guards(server: Server) -> None:
    """Admin routes arrive with documents; these test-only routes prove the guard."""
    app = server.client.app
    for path, recent in (("/test/read", False), ("/test/write", True)):
        guard = require(Action.MANAGE_DOCUMENTS, recent_sign_in=recent)
        app.get(path, dependencies=[Depends(guard)])(lambda: {})  # type: ignore[attr-defined]
    fresh = token(role="admin", firebase=TOTP)
    old = token(role="admin", firebase=TOTP, auth_time=int(time.time()) - 3601)
    head = token(role="dept_head", firebase=TOTP)

    assert server.outcome(fresh, "/test/write") == (200, "ok")
    assert server.outcome(old, "/test/read") == (200, "ok")
    assert server.outcome(old, "/test/write") == (403, "sign_in_too_old")
    assert server.outcome(head, "/test/read") == (403, "forbidden")
    assert server.outcome(token(role="admin"), "/test/read") == (403, "second_factor_required")


def test_rate_limit_is_per_user(credentials_file: Path, server: Server) -> None:
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    app = create_app(
        settings(
            firebase_project_id=tokens.PROJECT,
            firebase_credentials_path=str(credentials_file),
            auth_rate_limit_per_minute=2,
        ),
        clock=lambda: now[0],
    )
    limited = Server(TestClient(app), server.accounts)
    first = token()
    assert [limited.get(first).status_code for _ in range(2)] == [200, 200]
    response = limited.get(first)
    assert (response.status_code, response.headers["Retry-After"]) == (429, "60")
    assert response.json()["error"]["code"] == "rate_limited"
    assert limited.get(token("u2")).status_code == 200
    now[0] += timedelta(seconds=60)
    assert limited.get(first).status_code == 200


@pytest.mark.parametrize(
    "fault", [TransportError("offline"), exceptions.UnavailableError("firebase is down")]
)
def test_provider_fault_is_503(
    server: Server, monkeypatch: pytest.MonkeyPatch, fault: Exception
) -> None:
    def fail(*_: object) -> None:
        raise fault

    monkeypatch.setattr(_auth_client.Client, "get_user", fail)
    assert server.outcome(token()) == (503, "unavailable")


def test_unconfigured_server_fails_closed() -> None:
    client = TestClient(create_app(settings()))
    response = client.get("/v1/auth/me", headers={"Authorization": "Bearer t"})
    assert (response.status_code, response.json()["error"]["code"]) == (503, "unavailable")


def test_security_headers_and_hidden_docs(server: Server) -> None:
    for response in (server.get(token()), server.get("bad"), server.client.get("/nope")):
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]
        assert response.headers["X-Request-ID"]
        assert "access-control-allow-origin" not in response.headers
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert server.client.get(path).status_code == 404
    root = server.client.get("/")
    assert root.status_code == 200
    assert root.json() == {"name": "NagarSethu", "status": "ok", "docs": None}


def test_docs_can_be_switched_on() -> None:
    client = TestClient(create_app(settings(api_docs_enabled=True)))
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/", "/v1/auth/me", "/v1/auth/logout"} <= paths.keys()
    root = client.get("/")
    assert root.status_code == 200
    assert root.json() == {"name": "NagarSethu", "status": "ok", "docs": "/docs"}
    assert client.get("/docs").status_code == 200


def test_cors_allows_configured_origins(server: Server) -> None:
    for origin in (
        "https://frontend-ashy-three-96.vercel.app",
        "https://async-document-processing-k1k2.onrender.com",
    ):
        preflight = server.client.options(
            "/healthz",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin


def test_unexpected_errors_reveal_nothing(server: Server) -> None:
    def boom() -> None:
        raise RuntimeError("database password is hunter2")

    server.client.app.get("/test/boom")(boom)  # type: ignore[attr-defined]
    response = server.client.get("/test/boom")
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal", "message": "something went wrong"}}


def test_logs_hold_no_token_or_email(server: Server, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    good = token("private")
    bad = tokens.sign(tokens.claims("private"), tokens.new_key())
    server.get(good)
    server.get(bad)
    assert "token rejected" in caplog.text
    for secret in (good, bad, good.split(".")[2], "private@example.com"):
        assert secret not in caplog.text


@pytest.mark.parametrize(
    ("enabled", "project", "allowed"),
    [(True, "demo-x", True), (False, "demo-x", False), (True, "real-x", False)],
)
def test_emulator_guard(enabled: bool, project: str, allowed: bool) -> None:
    cfg = settings(
        firebase_auth_emulator_host="localhost:9099",
        auth_emulator_enabled=enabled,
        firebase_project_id=project,
    )
    if allowed:
        check_emulator_setting(cfg)
    else:
        with pytest.raises(RuntimeError):
            check_emulator_setting(cfg)
