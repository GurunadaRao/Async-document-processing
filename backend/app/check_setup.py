"""Milestone 0: check the outside services. `uv run python -m app.check_setup`

Prints one line per check. Never prints a secret. Sends Gemini only a fixed test sentence.
"""

import asyncio
import sys
from pathlib import Path

import httpx
from firebase_admin import auth as fb_auth
from sqlalchemy import text

from app.adapters.db import engine
from app.adapters.firebase import firebase_app, is_configured
from app.adapters.storage import S3ObjectStore, object_store
from app.config import Settings, get_settings

GEMINI = "https://generativelanguage.googleapis.com/v1beta/models"


async def database(cfg: Settings) -> str:
    async with engine().connect() as conn:
        version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
    return f"connected, migration {version}"


async def firebase_web(cfg: Settings) -> str:
    missing = [
        name.upper()
        for name in ("firebase_project_id", "firebase_web_api_key", "firebase_auth_domain",
                     "firebase_app_id")
        if not getattr(cfg, name)
    ]  # fmt: skip
    if missing:
        raise RuntimeError(f"set {', '.join(missing)} in .env")
    return f"web settings present for {cfg.firebase_project_id}"


async def firebase_server(cfg: Settings) -> str:
    path = cfg.firebase_credentials_path or cfg.google_application_credentials
    if not is_configured(cfg) or not path:
        raise RuntimeError("set FIREBASE_CREDENTIALS_PATH to a service account JSON file")
    if not Path(path).is_file():  # noqa: ASYNC240 - one-off script
        raise RuntimeError("the service account file does not exist")
    await asyncio.to_thread(fb_auth.list_users, max_results=1, app=firebase_app(cfg))
    return "service account works"


async def storage(cfg: Settings) -> str:
    store = object_store(cfg)
    if not isinstance(store, S3ObjectStore):
        raise RuntimeError("set S3_BUCKET, S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY")
    await store.check_bucket()
    return f"bucket {cfg.s3_bucket} answers"


async def push(cfg: Settings) -> str:
    if not (cfg.firebase_vapid_key and cfg.firebase_messaging_sender_id):
        raise RuntimeError("set FIREBASE_VAPID_KEY and FIREBASE_MESSAGING_SENDER_ID")
    return "push settings present (a real push is still untested)"


async def gemini(cfg: Settings) -> str:
    if not cfg.gemini_api_key:
        raise RuntimeError("set GEMINI_API_KEY")
    calls = {
        "gemini-embedding-2:embedContent": {
            "content": {"parts": [{"text": "task: search result | query: test"}]},
            "output_dimensionality": 768,
        },
        f"{cfg.gemini_draft_model}:generateContent": {
            "contents": [{"parts": [{"text": "Say ok."}]}]
        },
    }
    async with httpx.AsyncClient(timeout=30) as client:
        for call, body in calls.items():
            response = await client.post(
                f"{GEMINI}/{call}", json=body, headers={"x-goog-api-key": cfg.gemini_api_key}
            )
            if response.is_error:
                raise RuntimeError(f"{call.split(':')[0]} answered {response.status_code}")
            if "embed" in call and len(response.json()["embedding"]["values"]) != 768:
                raise RuntimeError("embedding is not 768 long")
    return "embedding and draft models answer"


CHECKS = (database, firebase_web, firebase_server, storage, push, gemini)


async def run() -> bool:
    ok = True
    for check in CHECKS:
        try:
            line = f"ok    {check.__name__}: {await check(get_settings())}"
        except Exception as exc:
            ok = False
            reason = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            line = f"FAIL  {check.__name__}: {reason}"
        sys.stdout.write(line + "\n")
    await engine().dispose()
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run()) else 1)
