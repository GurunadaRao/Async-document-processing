"""Composition root: the only place adapters are built and handed to services."""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine

from app.adapters.case_repo import SqlCaseStore
from app.adapters.document_repo import SqlDocumentStore, SqlPassageSearch
from app.adapters.embedder import GeminiEmbedder
from app.adapters.firebase import FirebaseTokenVerifier, check_emulator_setting
from app.adapters.notification_repo import SqlNotificationStore
from app.adapters.precedent_repo import SqlPrecedentStore
from app.api import cases, documents, errors, middleware, notifications, precedents
from app.api.routes import router
from app.config import Settings, get_settings
from app.domain.rate_limit import RateLimiter
from app.services.act_on_case import ActOnCase
from app.services.authentication import Authenticator, TokenVerifier
from app.services.find_passages import FindPassages
from app.services.manage_documents import ManageDocuments
from app.services.notifications import Notifications
from app.services.ports import Embedder
from app.services.precedents import ManagePrecedents
from app.services.read_cases import ReadCases
from app.services.submit_case import SubmitCase


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings,
    *,
    verifier: TokenVerifier | None = None,
    clock: Callable[[], datetime] = utc_now,
    embedder: Embedder | None = None,
) -> FastAPI:
    check_emulator_setting(settings)
    docs = settings.api_docs_enabled
    engine = create_async_engine(settings.vmax_database_url, pool_pre_ping=True)  # connects lazily

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(
        title="V-MAX",
        lifespan=lifespan,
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
    store = SqlCaseStore(engine)
    app.state.read_cases = ReadCases(store, clock)
    app.state.act_on_case = ActOnCase(store, clock)
    app.state.manage_documents = ManageDocuments(SqlDocumentStore(engine), clock)
    if embedder is None and settings.ai_enabled and settings.gemini_api_key:
        embedder = GeminiEmbedder(settings.gemini_api_key)
    app.state.submit_case = SubmitCase(store, clock, embedder)
    app.state.find_passages = FindPassages(store, SqlPassageSearch(engine), embedder, clock)
    app.state.manage_precedents = ManagePrecedents(SqlPrecedentStore(engine), clock)
    app.state.notifications = Notifications(SqlNotificationStore(engine), clock)
    errors.install(app)
    middleware.install(app, docs_enabled=docs)
    app.include_router(router)
    app.include_router(cases.router)
    app.include_router(documents.router)
    app.include_router(precedents.router)
    app.include_router(notifications.router)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app(get_settings())
