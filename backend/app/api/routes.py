import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.auth import CurrentUser, get_authenticator
from app.api.devices import get_devices
from app.api.schemas import AuthConfig, Departments, Health, Me, ServiceInfo
from app.config import Settings
from app.domain.departments import DEPARTMENTS
from app.domain.errors import DatabaseUnavailable
from app.domain.policy import case_scope, sections
from app.services.authentication import Authenticator
from app.services.push import Devices

router = APIRouter()
logger = logging.getLogger("vmax.auth")


@router.get("/")
@router.head("/", include_in_schema=False)
async def root(request: Request) -> ServiceInfo:
    cfg: Settings = request.app.state.settings
    return ServiceInfo(
        name="NagarSethu",
        status="ok",
        docs="/docs" if cfg.api_docs_enabled else None,
    )


@router.get("/healthz")
async def healthz() -> Health:
    return Health(status="ok")


@router.get("/readyz")
async def readyz(request: Request) -> Health:
    """Healthy only if the database answers. `/healthz` says no more than that the process runs."""
    await request.app.state.ready()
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
    return Me(
        uid=user.uid,
        email=user.email,
        role=user.role,
        department=user.department,
        scope=case_scope(user).kind,
        sections=sections(user),
    )


@router.post("/v1/auth/logout", status_code=204)
async def logout(
    user: CurrentUser,
    authenticator: Annotated[Authenticator, Depends(get_authenticator)],
    devices: Annotated[Devices, Depends(get_devices)],
) -> None:
    """Sign out on every device: all tokens issued before now stop working."""
    await authenticator.sign_out_everywhere(user)  # first: it must not wait on the database
    try:
        await devices.remove_all(user)  # a signed-out browser must stop receiving pushes
    except DatabaseUnavailable:
        logger.warning("signed out, but the device list could not be cleared")


@router.get("/v1/departments")
async def departments(_: CurrentUser) -> Departments:
    return Departments(items=list(DEPARTMENTS))
