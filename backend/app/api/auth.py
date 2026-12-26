"""Dependencies that put the caller into a route."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.domain.errors import Forbidden, InvalidToken
from app.domain.policy import Action, User, can
from app.domain.session import require_recent_sign_in
from app.services.authentication import Authenticator

_bearer = HTTPBearer(auto_error=False, description="Firebase ID token")


def get_authenticator(request: Request) -> Authenticator:
    authenticator: Authenticator = request.app.state.authenticator
    return authenticator


async def require_user(
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    authenticator: Annotated[Authenticator, Depends(get_authenticator)],
) -> User:
    if token is None:
        raise InvalidToken
    return await authenticator.authenticate(token.credentials)


CurrentUser = Annotated[User, Depends(require_user)]


def require(action: Action, *, recent_sign_in: bool = False) -> Callable[..., object]:
    """Guard for actions that do not depend on a particular case, such as admin routes."""

    async def guard(request: Request, user: CurrentUser) -> User:
        if not can(user, action):
            raise Forbidden
        if recent_sign_in:
            require_recent_sign_in(user.signed_in_at, request.app.state.clock())
        return user

    return guard
