"""Use case: triage one waiting case in fixed steps. The worker runs it in a loop.

The steps and their order are in `domain/triage_graph.py`; this runs one node at a time and does
the I/O. The model gets no tools and writes nothing: its replies
are checked against fixed values and applied like a person's change, as `system`.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import partial

from app.domain import cases, drafts, triage
from app.domain.cases import Case, CaseType
from app.domain.departments import UNASSIGNED
from app.domain.errors import ProviderBusy, ProviderFailed
from app.domain.ingestion import redact
from app.domain.notifications import Kind
from app.domain.triage import Classification, TriageClaim
from app.domain.triage_graph import Node, TriageState, next_node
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

        state = TriageState(case.type, description, bool(run.routine), query=description)
        node = Node.CLASSIFY
        if run.classified:  # a later attempt does not ask again
            node = next_node(node, state)
        steps: dict[Node, Callable[[TriageState], Awaitable[None]]] = {
            Node.CLASSIFY: partial(self._classify, claim),
            Node.RETRIEVE: self._retrieve,
            Node.GRADE: self._grade,
            Node.REWRITE: self._rewrite,
            Node.DRAFT: self._draft,
            Node.VERIFY: self._verify,
        }
        while node is not Node.END:
            await steps[node](state)
            state.path.append(node)
            node = next_node(node, state)

        async with self._store.transaction() as repo:
            saved = await repo.finish(claim, state.draft, self._clock())
        logger.info(
            "case %s triaged%s: %s",
            claim.case_id,
            ", with a draft" if saved and state.draft else "",
            " > ".join(state.path),  # node names only, never the text
        )

    async def _classify(self, claim: TriageClaim, state: TriageState) -> None:
        reply = await self._model.generate(
            triage.CLASSIFY_INSTRUCTIONS, triage.request_text(state.description), triage.SCHEMA
        )
        verdict = triage.accept(reply)
        await self._apply(claim, verdict)
        state.routine = verdict is not None and verdict.routine

    async def _retrieve(self, state: TriageState) -> None:
        assert state.query is not None
        vector = await self._embedder.embed_query(state.query)
        state.found = await self._search.nearest(vector, self._embedder.model, drafts.PASSAGES)
        state.searches += 1

    async def _grade(self, state: TriageState) -> None:
        state.passages = drafts.relevant(state.found)

    async def _rewrite(self, state: TriageState) -> None:
        """The model chooses other words to search with, or to stop."""
        reply = await self._model.generate(
            drafts.REWRITE_INSTRUCTIONS,
            drafts.rewrite_text(state.description),
            drafts.REWRITE_SCHEMA,
        )
        assert state.query is not None
        rewritten = drafts.accept_rewrite(reply, state.query)
        state.query = None if rewritten is None else redact(rewritten)

    async def _draft(self, state: TriageState) -> None:
        question = state.case_type is CaseType.QUESTION
        instructions = drafts.INSTRUCTIONS if question else drafts.PROBLEM_INSTRUCTIONS
        reply = await self._model.generate(
            instructions, drafts.request_text(state.description, state.passages), drafts.SCHEMA
        )
        state.draft = drafts.accept(reply, state.passages)

    async def _verify(self, state: TriageState) -> None:
        """A draft that says more than its passages do is dropped."""
        assert state.draft is not None
        reply = await self._model.generate(
            drafts.VERIFY_INSTRUCTIONS,
            drafts.verify_text(state.description, state.draft),
            drafts.VERIFY_SCHEMA,
        )
        if not drafts.supported(reply):
            state.draft = None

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

    async def _fail(self, claim: TriageClaim) -> None:
        now = self._clock()
        async with self._store.transaction() as repo:
            await repo.fail_attempt(claim, now + claim.attempt * RETRY_WAIT, now)
