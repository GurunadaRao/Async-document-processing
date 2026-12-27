"""Authenticator codes. These routes need a Google sign-in but, by nature, no second factor."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from app.api.auth import _bearer, get_authenticator
from app.domain.errors import InvalidToken
from app.domain.session import VerifiedToken
from app.services.authentication import Authenticator
from app.services.totp import Totp

router = APIRouter(prefix="/v1/auth/totp")


class Status(BaseModel):
    enrolled: bool
    verified: bool


class NewSetup(BaseModel):
    secret: str
    uri: str


class Code(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


def get_totp(request: Request) -> Totp:
    service: Totp = request.app.state.totp
    return service


async def signed_in(
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    authenticator: Annotated[Authenticator, Depends(get_authenticator)],
) -> VerifiedToken:
    if token is None:
        raise InvalidToken
    return await authenticator.identify(token.credentials)


SignedIn = Annotated[VerifiedToken, Depends(signed_in)]
Service = Annotated[Totp, Depends(get_totp)]


@router.get("")
async def status(token: SignedIn, service: Service) -> Status:
    enrolled, verified = await service.status(token)
    return Status(enrolled=enrolled, verified=verified)


@router.post("/setup")
async def setup(token: SignedIn, service: Service) -> NewSetup:
    made = await service.setup(token)
    return NewSetup(secret=made.secret, uri=made.uri)


@router.post("/verify", status_code=204)
async def verify(body: Code, token: SignedIn, service: Service) -> None:
    await service.verify(token, body.code)
