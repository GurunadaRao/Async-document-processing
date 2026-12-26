"""Use case: a user reports a problem or asks a question. A duplicate joins the open case."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from app.domain import cases, duplicates
from app.domain.cases import Case, CaseType, NewReport, Report
from app.domain.errors import StorageUnavailable
from app.domain.ingestion import redact
from app.domain.notifications import Kind
from app.domain.policy import User
from app.domain.uploads import MAX_PHOTO_BYTES, staging_key
from app.services.ports import CaseRepository, CaseStore, Embedder, ObjectStore
from app.services.uploads import read_staged

MATCH_TIMEOUT = 3.0  # seconds; a submission is never kept waiting longer for AI

logger = logging.getLogger("vmax.submit")


@dataclass(frozen=True)
class Submitted:
    case: Case
    own_reports: list[Report]
    created: bool  # False when the same key had already been used
    merged: bool  # it joined a case that was already open


class SubmitCase:
    def __init__(
        self,
        store: CaseStore,
        clock: Callable[[], datetime],
        embedder: Embedder | None = None,  # None while AI is off
        storage: ObjectStore | None = None,  # needed only for photos
        clean_photo: Callable[[bytes], bytes] | None = None,
    ) -> None:
        self._store = store
        self._clock = clock
        self._embedder = embedder
        self._storage = storage
        self._clean_photo = clean_photo

    async def __call__(
        self, user: User, key: UUID, report: NewReport, upload_id: UUID | None = None
    ) -> Submitted:
        # Asked first, so a repeat or a user over the limit costs no AI call.
        async with self._store.transaction() as repo:
            earlier = await self._earlier(repo, user, key)
        if earlier is not None:
            return earlier
        # No transaction is held while storage or the provider answers.
        photo_key: str | None = None
        if upload_id is not None:
            photo_key = await self._keep_photo(user, upload_id)
        try:
            vector = await self._embed(report)
            submitted = await self._write(user, key, report, vector, photo_key)
        except Exception:
            await self._discard(photo_key)
            raise
        if upload_id is not None:
            if not submitted.created:
                await self._discard(photo_key)  # the same key was sent twice at once
            await self._discard(staging_key(user.uid, upload_id))
        return submitted

    async def _keep_photo(self, user: User, upload_id: UUID) -> str:
        """Stores a copy without metadata; the uploaded original is never shown to anyone."""
        if self._storage is None or self._clean_photo is None:
            raise StorageUnavailable
        original = await read_staged(self._storage, user.uid, upload_id, MAX_PHOTO_BYTES)
        clean = await asyncio.to_thread(self._clean_photo, original)
        photo_key = f"photos/{uuid4()}.jpg"
        await self._storage.put(photo_key, clean, "image/jpeg")
        return photo_key

    async def _discard(self, key: str | None) -> None:
        if key is not None and self._storage is not None:
            await self._storage.delete(key)

    async def _write(
        self,
        user: User,
        key: UUID,
        report: NewReport,
        vector: list[float] | None,
        photo_key: str | None,
    ) -> Submitted:
        async with self._store.transaction() as repo:
            earlier = await self._earlier(repo, user, key)  # again, now that we will write
            if earlier is not None:
                return earlier
            now = self._clock()
            case_id = None
            if vector is not None and self._embedder is not None:
                case_id = await self._match(repo, report, vector, self._embedder.model)
            merged = case_id is not None
            if case_id is None:
                case_id = await create_case(repo, report, now)
            report_id = await repo.add_report(case_id, user.uid, key, report, now, photo_key)
            if vector is not None and self._embedder is not None:
                await repo.add_embedding(report_id, vector, self._embedder.model)
            if merged:
                await repo.add_event(case_id, user.uid, "merged", now)
                await repo.notify_one(user.uid, case_id, Kind.SUBMITTED, now)
                await self._boost(repo, case_id, now)
            else:
                await repo.add_event(case_id, user.uid, "submitted", now)
                await repo.queue_triage(case_id, now)  # the worker triages it later
                await repo.notify(case_id, Kind.SUBMITTED, now)
                await repo.notify(case_id, Kind.ASSIGNED, now)
            return await self._result(repo, user, case_id, created=True, merged=merged)

    async def _earlier(self, repo: CaseRepository, user: User, key: UUID) -> Submitted | None:
        """What this key already made. Otherwise checks the hourly limit."""
        # The lock makes the key check and the hourly count safe against parallel requests.
        await repo.lock_reporter(user.uid)
        case_id = await repo.case_for_key(user.uid, key)
        if case_id is not None:
            return await self._result(repo, user, case_id, created=False, merged=False)
        now = self._clock()
        recent = await repo.report_times_since(user.uid, now - cases.SUBMISSION_WINDOW)
        cases.check_submission_limit(recent, now)
        return None

    async def _embed(self, report: NewReport) -> list[float] | None:
        """None if AI is off, slow or failing: the report then gets its own case."""
        if self._embedder is None:
            return None
        try:
            async with asyncio.timeout(MATCH_TIMEOUT):
                return (await self._embedder.embed_reports([redact(report.description)]))[0]
        except Exception as exc:  # submitting a report must never fail because of AI
            # The type only: a message could repeat the report's text.
            logger.warning("no duplicate check: %s", type(exc).__name__)
            return None

    async def _match(
        self, repo: CaseRepository, report: NewReport, vector: list[float], model: str
    ) -> UUID | None:
        await repo.lock_matching(report.type, report.department)
        found = await repo.duplicate_candidates(report.type, report.department, model)
        case_id = duplicates.closest(report, vector, found)
        # It may have been resolved since it was read.
        if case_id is None or not await repo.lock_unresolved(case_id):
            return None
        return case_id

    async def _boost(self, repo: CaseRepository, case_id: UUID, now: datetime) -> None:
        case = await repo.get_case(case_id)
        assert case is not None
        reporters = {r.reporter_uid for r in await repo.reports(case_id)}
        priority = duplicates.boosted(case.priority)
        if case.type is not CaseType.PROBLEM or priority is None:
            return
        if len(reporters) < duplicates.BOOST_REPORTERS:
            return
        events = await repo.events(case_id)
        if any(e.action == "priority_changed" and e.actor_uid != "system" for e in events):
            return  # a person chose the priority
        deadline = cases.deadline_for(priority, case.clock_started_at)
        if await repo.boost_priority(case_id, priority, deadline, now):
            change = {"from": case.priority.value, "to": priority.value}
            await repo.add_event(case_id, "system", "priority_changed", now, change)

    async def _result(
        self, repo: CaseRepository, user: User, case_id: UUID, *, created: bool, merged: bool
    ) -> Submitted:
        case = await repo.get_case(case_id)
        assert case is not None
        own = [r for r in await repo.reports(case_id) if r.reporter_uid == user.uid]
        return Submitted(case, own, created, merged)


async def create_case(repo: CaseRepository, report: NewReport, now: datetime) -> UUID:
    """A new case whose clock starts at `now`."""
    for _ in range(3):
        case_id = await repo.create_case(
            report,
            tracking_id=cases.new_tracking_id(now),
            status=cases.initial_status(report.type),
            deadline_at=cases.initial_deadline(report.type, now),
            now=now,
        )
        if case_id is not None:
            return case_id
    raise RuntimeError("no free tracking id")
