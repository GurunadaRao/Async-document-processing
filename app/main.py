"""Application entry point.

Phase 0 scaffold: the app starts and serves /healthz, and every router in the
plan is mounted so that adding a route cannot require touching this file. No
business logic, no database, no auth yet.
"""

from fastapi import FastAPI

from app.api import (
    routes_admin,
    routes_documents,
    routes_health,
    routes_jobs,
    routes_query,
)


def create_app() -> FastAPI:
    app = FastAPI(
        title="V-MAX",
        version="0.0.0",
        description="Asynchronous document processing and retrieval service",
    )

    app.include_router(routes_health.router)
    app.include_router(routes_documents.router)
    app.include_router(routes_jobs.router)
    app.include_router(routes_query.router)
    app.include_router(routes_admin.router)

    return app


app = create_app()
