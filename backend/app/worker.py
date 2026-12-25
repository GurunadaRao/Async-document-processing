"""The background worker: `uv run python -m app.worker`. Makes uploaded documents searchable."""

import asyncio
import logging
from datetime import UTC, datetime

from app.adapters.db import engine
from app.adapters.embedder import GeminiEmbedder
from app.adapters.ingestion_repo import SqlIngestionStore
from app.adapters.parser import SubprocessParser
from app.config import get_settings
from app.services.ingest_document import IngestDocument

IDLE_SECONDS = 5
logger = logging.getLogger("vmax.worker")


def utc_now() -> datetime:
    return datetime.now(UTC)


async def run() -> None:
    cfg = get_settings()
    if not (cfg.ai_enabled and cfg.gemini_api_key):
        # Documents stay queued until the worker is started with AI on.
        logger.warning("AI is off or GEMINI_API_KEY is not set; nothing to do")
        return
    ingest = IngestDocument(
        SqlIngestionStore(engine()),
        SubprocessParser(),
        GeminiEmbedder(cfg.gemini_api_key),
        utc_now,
    )
    logger.info("worker started")
    while True:
        try:
            busy = await ingest.run_once()
        except Exception:
            logger.exception("worker step failed")
            busy = False
        if not busy:
            await asyncio.sleep(IDLE_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
