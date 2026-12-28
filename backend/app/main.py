"""Composition root: the only place adapters are built and handed to services."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import create_async_engine

from app import jobs
from app.adapters.case_repo import SqlCaseStore
from app.adapters.db import ping
from app.adapters.document_repo import SqlDocumentStore, SqlPassageSearch
from app.adapters.embedder import GeminiEmbedder
from app.adapters.firebase import FirebaseTokenVerifier, check_emulator_setting
from app.adapters.notification_repo import SqlNotificationStore
from app.adapters.photos import clean_photo
from app.adapters.precedent_repo import SqlPrecedentStore
from app.adapters.push_repo import SqlPushStore
from app.adapters.secret_box import SecretBox
from app.adapters.storage import object_store
from app.adapters.totp_repo import SqlTotpStore
from app.api import (
    cases,
    devices,
    documents,
    errors,
    middleware,
    notifications,
    precedents,
    totp,
    uploads,
)
from app.api.routes import router
from app.config import Settings, get_settings
from app.domain.rate_limit import RateLimiter
from app.services.act_on_case import ActOnCase
from app.services.authentication import Authenticator, TokenVerifier
from app.services.find_passages import FindPassages
from app.services.manage_documents import ManageDocuments
from app.services.notifications import Notifications
from app.services.ports import Embedder, ObjectStore
from app.services.precedents import ManagePrecedents
from app.services.push import Devices
from app.services.read_cases import ReadCases
from app.services.submit_case import SubmitCase
from app.services.totp import Totp
from app.services.uploads import StartUpload
from app.services.view_photo import ViewPhoto


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings,
    *,
    verifier: TokenVerifier | None = None,
    clock: Callable[[], datetime] = utc_now,
    embedder: Embedder | None = None,
    storage: ObjectStore | None = None,
) -> FastAPI:
    check_emulator_setting(settings)
    docs = settings.api_docs_enabled
    engine = create_async_engine(settings.vmax_database_url, pool_pre_ping=True)  # connects lazily

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        running = asyncio.create_task(jobs.run()) if settings.run_jobs_in_api else None
        yield
        if running:
            # A claimed item is taken up again when its lease runs out.
            running.cancel()
            with suppress(asyncio.CancelledError):
                await running
        await engine.dispose()

    app = FastAPI(
        title="NagarSethu",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.clock = clock
    app.state.ready = lambda: ping(engine)
    storage = storage or object_store(settings)
    app.state.storage = storage
    box = SecretBox(settings.totp_encryption_key) if settings.totp_encryption_key else None
    app.state.totp = Totp(SqlTotpStore(engine), box, clock)
    app.state.authenticator = Authenticator(
        verifier or FirebaseTokenVerifier(settings),
        RateLimiter(settings.auth_rate_limit_per_minute, clock),
        app.state.totp,
    )
    store = SqlCaseStore(engine)
    app.state.read_cases = ReadCases(store, clock)
    app.state.act_on_case = ActOnCase(store, clock)
    app.state.manage_documents = ManageDocuments(SqlDocumentStore(engine), clock, storage)
    if embedder is None and settings.ai_enabled and settings.gemini_api_key:
        embedder = GeminiEmbedder(settings.gemini_api_key)
    app.state.submit_case = SubmitCase(store, clock, embedder, storage, clean_photo)
    app.state.start_upload = StartUpload(storage, clock)
    app.state.view_photo = ViewPhoto(app.state.read_cases, storage)
    app.state.find_passages = FindPassages(store, SqlPassageSearch(engine), embedder, clock)
    app.state.manage_precedents = ManagePrecedents(SqlPrecedentStore(engine), clock)
    app.state.devices = Devices(SqlPushStore(engine), clock)
    app.state.notifications = Notifications(SqlNotificationStore(engine), clock)
    errors.install(app)
    middleware.install(app, docs_enabled=docs)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(cases.router)
    app.include_router(documents.router)
    app.include_router(precedents.router)
    app.include_router(notifications.router)
    app.include_router(uploads.router)
    app.include_router(devices.router)
    app.include_router(totp.router)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app(get_settings())
