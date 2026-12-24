import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import app
from app.policy import Role

client = TestClient(app)
HEADERS = {"Authorization": "Bearer t"}


def fake_firebase(monkeypatch: pytest.MonkeyPatch, claims: dict[str, object]) -> None:
    monkeypatch.setattr(auth, "is_configured", lambda: True)
    monkeypatch.setattr(auth, "firebase_app", lambda: None)
    monkeypatch.setattr(auth.fb_auth, "verify_id_token", lambda *a, **k: claims)


def test_missing_token_is_rejected() -> None:
    assert client.get("/v1/auth/me").status_code == 401


def test_unconfigured_server_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth, "is_configured", lambda: False)
    assert client.get("/v1/auth/me", headers=HEADERS).status_code == 503


def test_unverified_email_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_firebase(monkeypatch, {"uid": "u", "email_verified": False})
    assert client.get("/v1/auth/me", headers=HEADERS).status_code == 403


def test_unknown_role_becomes_citizen(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_firebase(monkeypatch, {"uid": "u", "email_verified": True, "role": "root"})
    assert client.get("/v1/auth/me", headers=HEADERS).json()["role"] == Role.CITIZEN
