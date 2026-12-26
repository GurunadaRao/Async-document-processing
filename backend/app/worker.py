"""The background worker: `uv run python -m app.worker`. Reads documents, indexes precedent
notes, triages cases and sends browser pushes."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.db import engine
from app.adapters.document_repo import SqlPassageSearch
from app.adapters.drafter import GeminiDrafter
from app.adapters.embedder import GeminiEmbedder
from app.adapters.firebase import firebase_app, is_configured
from app.adapters.ingestion_repo import SqlIngestionStore
from app.adapters.parser import SubprocessParser
from app.adapters.precedent_repo import SqlPrecedentStore
from app.adapters.push import FirebasePusher
from app.adapters.push_repo import SqlPushStore
from app.adapters.storage import object_store
from app.adapters.triage_repo import SqlTriageStore
from app.config import Settings, get_settings
from app.services.ingest_document import IngestDocument
from app.services.precedents import IndexPrecedent
from app.services.push import SendPushes
from app.services.triage_case import TriageCase

IDLE_SECONDS = 5
logger = logging.getLogger("vmax.worker")

Step = Callable[[], Awaitable[bool]]


def utc_now() -> datetime:
    return datetime.now(UTC)


async def repeat(*steps: Step) -> None:
    while True:
        busy = False
        for step in steps:  # one of each, so none starves the others
            try:
                busy = await step() or busy
            except Exception:
                logger.exception("worker step failed")
        if not busy:
            await asyncio.sleep(IDLE_SECONDS)


def ai_steps(cfg: Settings, database: AsyncEngine) -> list[Step]:
    if not (cfg.ai_enabled and cfg.gemini_api_key):
        # Documents and cases stay queued until the worker is started with AI on.
        logger.warning("AI is off or GEMINI_API_KEY is not set; no reading or triage")
        return []
    embedder = GeminiEmbedder(cfg.gemini_api_key)
    ingest = IngestDocument(
        SqlIngestionStore(database), SubprocessParser(), embedder, utc_now, object_store(cfg)
    )
    precedent = IndexPrecedent(SqlPrecedentStore(database), embedder, utc_now)
    triage = TriageCase(
        SqlTriageStore(database),
        SqlPassageSearch(database),
        embedder,
        GeminiDrafter(cfg.gemini_api_key, model=cfg.gemini_draft_model),
        utc_now,
    )
    return [ingest.run_once, precedent.run_once, triage.run_once]


def push_steps(cfg: Settings, database: AsyncEngine) -> list[Step]:
    # The Auth emulator has no push service, so nothing is sent beside it.
    if not is_configured(cfg) or cfg.firebase_auth_emulator_host:
        logger.warning("Firebase credentials are not set; no browser pushes")
        return []
    pusher = FirebasePusher(firebase_app(cfg))
    return [SendPushes(SqlPushStore(database), pusher, utc_now).run_once]


async def run() -> None:
    cfg = get_settings()
    database = engine()
    # Separate tasks: reading a large document must not delay a push.
    loops = [steps for steps in (ai_steps(cfg, database), push_steps(cfg, database)) if steps]
    if not loops:
        return
    logger.info("worker started")
    await asyncio.gather(*(repeat(*steps) for steps in loops))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
