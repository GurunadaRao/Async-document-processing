"""Shared dependencies: database session, caller identity, operator check.

Phase 4. Empty until the session factory and the auth decision (D9) exist. The
module exists so routers import a stable name instead of reaching for globals.

Rule for whoever implements this: an empty `API_TOKEN` must reject the request,
not fall open.
"""
