from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.auth import CurrentUser, get_authenticator
from app.api.schemas import AuthConfig, Departments, Health, Me
from app.config import Settings
from app.domain.departments import DEPARTMENTS
from app.services.authentication import Authenticator

router = APIRouter()


@router.get("/healthz")
async def healthz() -> Health:
    return Health(status="ok")


@router.get("/v1/auth/config")
async def auth_config(request: Request) -> AuthConfig:
    """Public values the browser needs to start Firebase."""
    cfg: Settings = request.app.state.settings
    emulator = cfg.firebase_auth_emulator_host if cfg.auth_emulator_enabled else ""
    return AuthConfig(
        apiKey=cfg.firebase_web_api_key,
        authDomain=cfg.firebase_auth_domain,
        projectId=cfg.firebase_project_id,
        appId=cfg.firebase_app_id,
        messagingSenderId=cfg.firebase_messaging_sender_id,
        vapidKey=cfg.firebase_vapid_key,
        authEmulatorUrl=f"http://{emulator}" if emulator else None,
    )


@router.get("/v1/auth/me")
async def me(user: CurrentUser) -> Me:
    return Me(uid=user.uid, email=user.email, role=user.role, department=user.department)


@router.post("/v1/auth/logout", status_code=204)
async def logout(
    user: CurrentUser, authenticator: Annotated[Authenticator, Depends(get_authenticator)]
) -> None:
    """Sign out on every device: all tokens issued before now stop working."""
    await authenticator.sign_out_everywhere(user)


@router.get("/v1/departments")
async def departments(_: CurrentUser) -> Departments:
    return Departments(items=list(DEPARTMENTS))
