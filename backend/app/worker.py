"""The background worker: `uv run python -m app.worker`. Reads documents and triages cases."""

import asyncio
import logging
from datetime import UTC, datetime

from app.adapters.db import engine
from app.adapters.document_repo import SqlPassageSearch
from app.adapters.drafter import GeminiDrafter
from app.adapters.embedder import GeminiEmbedder
from app.adapters.ingestion_repo import SqlIngestionStore
from app.adapters.parser import SubprocessParser
from app.adapters.precedent_repo import SqlPrecedentStore
from app.adapters.triage_repo import SqlTriageStore
from app.config import get_settings
from app.services.ingest_document import IngestDocument
from app.services.precedents import IndexPrecedent
from app.services.triage_case import TriageCase

IDLE_SECONDS = 5
logger = logging.getLogger("vmax.worker")


def utc_now() -> datetime:
    return datetime.now(UTC)


async def run() -> None:
    cfg = get_settings()
    if not (cfg.ai_enabled and cfg.gemini_api_key):
        # Documents and cases stay queued until the worker is started with AI on.
        logger.warning("AI is off or GEMINI_API_KEY is not set; nothing to do")
        return
    database = engine()
    embedder = GeminiEmbedder(cfg.gemini_api_key)
    ingest = IngestDocument(SqlIngestionStore(database), SubprocessParser(), embedder, utc_now)
    triage = TriageCase(
        SqlTriageStore(database),
        SqlPassageSearch(database),
        embedder,
        GeminiDrafter(cfg.gemini_api_key, model=cfg.gemini_draft_model),
        utc_now,
    )
    precedent = IndexPrecedent(SqlPrecedentStore(database), embedder, utc_now)
    logger.info("worker started")
    while True:
        busy = False
        for step in (
            ingest.run_once,
            precedent.run_once,
            triage.run_once,
        ):  # one of each, so neither starves
            try:
                busy = await step() or busy
            except Exception:
                logger.exception("worker step failed")
        if not busy:
            await asyncio.sleep(IDLE_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
