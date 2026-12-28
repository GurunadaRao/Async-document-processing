"""The worker and the escalation run inside the API process, for a host with no free worker or
scheduler. Off unless RUN_JOBS_IN_API is set; `app.worker` and `app.escalate` remain the way to run
them apart."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app import worker
from app.adapters.case_repo import SqlCaseStore
from app.adapters.db import engine
from app.services.escalate_cases import EscalateCases

ESCALATE_SECONDS = 300
logger = logging.getLogger("vmax.jobs")


async def every(seconds: float, step: Callable[[], Awaitable[object]]) -> None:
    """Run at once, then again after each wait. A failure is logged and does not end the loop."""
    while True:
        try:
            await step()
        except Exception:
            logger.exception("scheduled step failed")
        await asyncio.sleep(seconds)


async def run() -> None:
    escalate = EscalateCases(SqlCaseStore(engine()), worker.utc_now)
    # Running at once matters: a sleeping host catches up on late cases as soon as it wakes.
    await asyncio.gather(worker.run(), every(ESCALATE_SECONDS, escalate))
