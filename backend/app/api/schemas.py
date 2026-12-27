"""Response bodies (docs/api.md)."""

from pydantic import BaseModel

from app.domain.policy import Role


class Health(BaseModel):
    status: str


class AuthConfig(BaseModel):
    apiKey: str
    authDomain: str
    projectId: str
    appId: str
    messagingSenderId: str
    vapidKey: str
    authEmulatorUrl: str | None = None  # local development against the Auth emulator only


class Me(BaseModel):
    uid: str
    email: str | None
    role: Role
    department: str | None


class Departments(BaseModel):
    items: list[str]
