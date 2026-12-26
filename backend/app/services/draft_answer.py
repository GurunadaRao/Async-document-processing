"""Use case: draft an answer for one waiting question. The worker runs it in a loop."""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from app.domain import drafts
from app.domain.drafts import Draft, DraftClaim
from app.domain.errors import ProviderBusy, ProviderFailed
from app.domain.ingestion import redact
from app.services.ports import CaseStore, Drafter, DraftStore, Embedder, PassageSearch

LEASE = timedelta(minutes=15)
BUSY_WAIT = timedelta(minutes=2)  # short: the draft model is often briefly overloaded
RETRY_WAIT = timedelta(minutes=5)  # for each attempt made

logger = logging.getLogger("vmax.drafts")


class DraftAnswer:
    def __init__(
        self,
        jobs: DraftStore,
        cases: CaseStore,
        search: PassageSearch,
        embedder: Embedder,
        drafter: Drafter,
        clock: Callable[[], datetime],
    ) -> None:
        self._jobs = jobs
        self._cases = cases
        self._search = search
        self._embedder = embedder
        self._drafter = drafter
        self._clock = clock

    async def run_once(self) -> bool:
        """False if nothing was waiting."""
        async with self._jobs.transaction() as repo:
            now = self._clock()
            await repo.fail_exhausted(now)
            claim = await repo.claim(now, now + LEASE)
        if claim is None:
            return False
        try:
            await self._save(claim, await self._draft(claim))
        except ProviderBusy:
            now = self._clock()
            async with self._jobs.transaction() as repo:
                await repo.release(claim, now + BUSY_WAIT, now)
            logger.warning("draft for case %s waits: provider busy", claim.case_id)
        except ProviderFailed:
            await self._fail(claim)
        except Exception:
            logger.exception("draft for case %s failed", claim.case_id)
            await self._fail(claim)
        return True

    async def _draft(self, claim: DraftClaim) -> Draft | None:
        async with self._cases.transaction() as repo:
            reports = await repo.reports(claim.case_id)
        # No transaction is held while the provider answers.
        question = redact(reports[0].description)
        vector = await self._embedder.embed_query(question)
        passages = await self._search.nearest(vector, self._embedder.model, drafts.PASSAGES)
        if not passages:
            return None
        reply = await self._drafter.generate(
            drafts.INSTRUCTIONS, drafts.request_text(question, passages), drafts.SCHEMA
        )
        return drafts.accept(reply, passages)

    async def _save(self, claim: DraftClaim, draft: Draft | None) -> None:
        async with self._jobs.transaction() as repo:
            saved = await repo.finish(claim, draft, self._clock())
        logger.info(
            "case %s %s", claim.case_id, "has a draft" if saved and draft else "has no new draft"
        )

    async def _fail(self, claim: DraftClaim) -> None:
        now = self._clock()
        async with self._jobs.transaction() as repo:
            await repo.fail_attempt(claim, now + claim.attempt * RETRY_WAIT, now)
