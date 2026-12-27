"""Run every 5 minutes by the host's scheduler, or by hand: `uv run python -m app.escalate`."""

import asyncio
import logging
from datetime import UTC, datetime

from app.adapters.case_repo import SqlCaseStore
from app.adapters.db import engine
from app.services.escalate_cases import EscalateCases


def utc_now() -> datetime:
    return datetime.now(UTC)


async def run() -> None:
    database = engine()
    reached = await EscalateCases(SqlCaseStore(database), utc_now)()
    logging.getLogger("vmax.escalate").info(
        "to department head: %s, to commissioner: %s", reached[1], reached[2]
    )
    await database.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
