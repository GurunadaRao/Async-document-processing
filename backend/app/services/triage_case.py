"""Use case: triage one waiting case in fixed steps. The worker runs it in a loop.

Classify, retrieve, score, route, draft. The model gets no tools and writes nothing: its replies
are checked against fixed values and applied like a person's change, as `system`.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from app.domain import cases, drafts, triage
from app.domain.cases import Case, CaseType
from app.domain.departments import UNASSIGNED
from app.domain.documents import FoundPassage
from app.domain.drafts import Draft
from app.domain.errors import ProviderBusy, ProviderFailed
from app.domain.ingestion import redact
from app.domain.notifications import Kind
from app.domain.triage import Classification, TriageClaim
from app.services.ports import Drafter, Embedder, PassageSearch, TriageRepository, TriageStore

LEASE = timedelta(minutes=15)
BUSY_WAIT = timedelta(minutes=2)  # short: the draft model is often briefly overloaded
RETRY_WAIT = timedelta(minutes=5)  # for each attempt made

logger = logging.getLogger("vmax.triage")


class TriageCase:
    def __init__(
        self,
        store: TriageStore,
        search: PassageSearch,
        embedder: Embedder,
        model: Drafter,
        clock: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._search = search
        self._embedder = embedder
        self._model = model
        self._clock = clock

    async def run_once(self) -> bool:
        """False if nothing was waiting."""
        async with self._store.transaction() as repo:
            now = self._clock()
            await repo.fail_exhausted(now)
            claim = await repo.claim(now, now + LEASE)
        if claim is None:
            return False
        try:
            await self._run(claim)
        except ProviderBusy:
            now = self._clock()
            async with self._store.transaction() as repo:
                await repo.release(claim, now + BUSY_WAIT, now)
            logger.warning("triage of case %s waits: provider busy", claim.case_id)
        except ProviderFailed:
            await self._fail(claim)
        except Exception:
            logger.exception("triage of case %s failed", claim.case_id)
            await self._fail(claim)
        return True

    async def _run(self, claim: TriageClaim) -> None:
        async with self._store.transaction() as repo:
            case = await repo.get_case(claim.case_id)
            reports = await repo.reports(claim.case_id)
            run = await repo.triage_run(claim.case_id)
        assert case is not None and run is not None
        # No transaction is held while the provider answers.
        description = redact(reports[0].description)

        routine = bool(run.routine)
        if not run.classified:  # a later attempt does not ask again
            reply = await self._model.generate(
                triage.CLASSIFY_INSTRUCTIONS, triage.request_text(description), triage.SCHEMA
            )
            verdict = triage.accept(reply)
            await self._apply(claim, verdict)
            routine = verdict is not None and verdict.routine

        draft = None
        if case.type is CaseType.QUESTION or routine:
            draft = await self._draft(case.type, description)
        async with self._store.transaction() as repo:
            saved = await repo.finish(claim, draft, self._clock())
        logger.info("case %s triaged%s", claim.case_id, ", with a draft" if saved and draft else "")

    async def _apply(self, claim: TriageClaim, verdict: Classification | None) -> None:
        async with self._store.transaction() as repo:
            now = self._clock()
            # A resolved case is never changed. Holding it also keeps a person from changing it
            # between our reading what they did and our writing.
            if not await repo.lock_unresolved(claim.case_id):
                return
            if not await repo.save_classification(claim, verdict, now) or verdict is None:
                return
            case = await repo.get_case(claim.case_id)
            assert case is not None
            events = await repo.events(claim.case_id)
            by_person = {e.action for e in events if e.actor_uid != "system"}
            if case.type is CaseType.PROBLEM and "priority_changed" not in by_person:
                await self._prioritise(repo, case, verdict, now)
            # A department the citizen or the commissioner chose is kept.
            if case.department == UNASSIGNED and "reassigned" not in by_person:
                if await repo.reassign(case, verdict.department, now):
                    change = {"from": case.department, "to": verdict.department}
                    await repo.add_event(case.id, "system", "reassigned", now, change)
                    await repo.notify(case.id, Kind.ASSIGNED, now)

    async def _prioritise(
        self, repo: TriageRepository, case: Case, verdict: Classification, now: datetime
    ) -> None:
        reporters = len({r.reporter_uid for r in await repo.reports(case.id)})
        priority = triage.priority_for(triage.severity(verdict.urgency, reporters))
        if reporters >= triage.MANY_REPORTERS:
            await repo.mark_boosted(case.id)  # the score already counts them
        if priority is case.priority:
            return
        # An automatic change only ever shortens a deadline.
        deadline = min(case.deadline_at, cases.deadline_for(priority, case.clock_started_at))
        if await repo.set_priority(case, priority, deadline, now):
            change = {"from": case.priority.value, "to": priority.value}
            await repo.add_event(case.id, "system", "priority_changed", now, change)

    async def _draft(self, case_type: CaseType, description: str) -> Draft | None:
        passages = await self._retrieve(description)
        if not passages:
            return None
        instructions = (
            drafts.INSTRUCTIONS if case_type is CaseType.QUESTION else drafts.PROBLEM_INSTRUCTIONS
        )
        reply = await self._model.generate(
            instructions, drafts.request_text(description, passages), drafts.SCHEMA
        )
        return drafts.accept(reply, passages)

    async def _retrieve(self, description: str) -> list[FoundPassage]:
        """Search, and grade what came back. If none of it is close, the model may choose other
        words and search again, or stop."""
        query = description
        for searches in range(1, drafts.MAX_SEARCHES + 1):
            vector = await self._embedder.embed_query(query)
            found = await self._search.nearest(vector, self._embedder.model, drafts.PASSAGES)
            passages = drafts.relevant(found)
            if passages or not found or searches == drafts.MAX_SEARCHES:
                return passages
            reply = await self._model.generate(
                drafts.REWRITE_INSTRUCTIONS,
                drafts.rewrite_text(description),
                drafts.REWRITE_SCHEMA,
            )
            rewritten = drafts.accept_rewrite(reply, query)
            if rewritten is None:
                return []
            query = redact(rewritten)
        return []

    async def _fail(self, claim: TriageClaim) -> None:
        now = self._clock()
        async with self._store.transaction() as repo:
            await repo.fail_attempt(claim, now + claim.attempt * RETRY_WAIT, now)
