"""Composition root: the only place adapters are built and handed to services."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import FastAPI

from app.adapters.firebase import FirebaseTokenVerifier, check_emulator_setting
from app.api import errors, middleware
from app.api.routes import router
from app.config import Settings, get_settings
from app.domain.rate_limit import RateLimiter
from app.services.authentication import Authenticator, TokenVerifier


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings,
    *,
    verifier: TokenVerifier | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    check_emulator_setting(settings)
    docs = settings.api_docs_enabled
    app = FastAPI(
        title="V-MAX",
        docs_url="/docs" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.clock = clock
    app.state.authenticator = Authenticator(
        verifier or FirebaseTokenVerifier(settings),
        RateLimiter(settings.auth_rate_limit_per_minute, clock),
    )
    errors.install(app)
    middleware.install(app, docs_enabled=docs)
    app.include_router(router)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app(get_settings())
