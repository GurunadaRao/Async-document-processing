"""Response bodies (docs/api.md)."""

from pydantic import BaseModel

from app.domain.policy import Role, ScopeKind, Section


class Health(BaseModel):
    status: str


class ServiceInfo(BaseModel):
    name: str
    status: str
    docs: str | None = None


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
    scope: ScopeKind  # which cases the lists hold
    sections: list[Section]


class Departments(BaseModel):
    items: list[str]
