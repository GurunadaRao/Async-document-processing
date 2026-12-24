from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import require_user
from app.config import get_settings
from app.policy import User

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/v1/auth/config")
async def auth_config() -> dict[str, str]:
    """Public values the browser needs to start Firebase."""
    cfg = get_settings()
    return {
        "apiKey": cfg.firebase_web_api_key,
        "authDomain": cfg.firebase_auth_domain,
        "projectId": cfg.firebase_project_id,
        "appId": cfg.firebase_app_id,
    }


@router.get("/v1/auth/me")
async def me(user: Annotated[User, Depends(require_user)]) -> User:
    return user
