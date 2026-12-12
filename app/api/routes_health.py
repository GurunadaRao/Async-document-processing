"""Health and metrics routes.

Phase 0: liveness only. The database check lands in Phase 4 and /metrics in
Phase 9, where the worker-metric transport is decided.
"""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
