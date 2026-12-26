"""Use case: a user reports a problem or asks a question."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain import cases
from app.domain.cases import Case, NewReport, Report
from app.domain.notifications import Kind
from app.domain.policy import User
from app.services.ports import CaseRepository, CaseStore


@dataclass(frozen=True)
class Submitted:
    case: Case
    own_reports: list[Report]
    created: bool  # False when the same key had already been used


class SubmitCase:
    def __init__(self, store: CaseStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def __call__(self, user: User, key: UUID, report: NewReport) -> Submitted:
        async with self._store.transaction() as repo:
            # The lock makes the key check and the hourly count safe against parallel requests.
            await repo.lock_reporter(user.uid)
            now = self._clock()
            case_id = await repo.case_for_key(user.uid, key)
            created = case_id is None
            if case_id is None:
                recent = await repo.report_times_since(user.uid, now - cases.SUBMISSION_WINDOW)
                cases.check_submission_limit(recent, now)
                case_id = await self._create(repo, report, now)
                await repo.add_report(case_id, user.uid, key, report, now)
                if report.type is cases.CaseType.QUESTION:
                    await repo.queue_draft(case_id, now)  # the worker drafts an answer later
                await repo.add_event(case_id, user.uid, "submitted", now)
                await repo.notify(case_id, Kind.SUBMITTED, now)
                await repo.notify(case_id, Kind.ASSIGNED, now)
            case = await repo.get_case(case_id)
            assert case is not None
            own = [r for r in await repo.reports(case_id) if r.reporter_uid == user.uid]
        return Submitted(case, own, created)

    async def _create(self, repo: CaseRepository, report: NewReport, now: datetime) -> UUID:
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
