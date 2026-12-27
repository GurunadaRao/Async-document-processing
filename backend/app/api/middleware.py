"""Request id, access log, security headers, and a last-resort error that leaks nothing."""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from app.api.errors import error_response

logger = logging.getLogger("vmax.request")

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
}
_CSP = "default-src 'none'; frame-ancestors 'none'"


def install(app: FastAPI, *, docs_enabled: bool) -> None:
    async def secure(request: Request, call_next: Callable[[Request], Awaitable[Response]]):
        request_id = uuid.uuid4().hex  # ours, never the caller's, so logs cannot be forged
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("request %s failed", request_id)
            response = error_response(500, "internal", "something went wrong")
        response.headers.update(SECURITY_HEADERS)
        if not docs_enabled:  # the interactive docs page needs scripts
            response.headers["Content-Security-Policy"] = _CSP
        response.headers["X-Request-ID"] = request_id
        route = request.scope.get("route")
        logger.info(
            "%s %s %s %s %.0fms",
            request_id,
            request.method,
            getattr(route, "path", "-"),  # the template, so ids stay out of the log
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        return response

    app.middleware("http")(secure)
