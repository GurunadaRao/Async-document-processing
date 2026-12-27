"""Use cases: every change to an existing case."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from app.domain import cases, precedents
from app.domain.cases import NewReport, Priority, Rating, Status
from app.domain.errors import Forbidden, InvalidState, ReportNotFound, StaleDraft
from app.domain.lifecycle import APPROVE, Transition
from app.domain.notifications import Kind
from app.domain.policy import Action, User, can
from app.services.ports import CaseStore
from app.services.read_cases import CaseDetail, draft_is_stale, load_detail
from app.services.submit_case import create_case


class ActOnCase:
    """Each call: what may they see, may they do it, is the case still in that state."""

    def __init__(self, store: CaseStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def transition(
        self,
        user: User,
        case_id: UUID,
        change: Transition,
        resolution: str | None = None,
        *,
        sources_rechecked: bool = False,
    ) -> CaseDetail:
        async with self._store.transaction() as repo:
            now = self._clock()
            case = (await load_detail(repo, user, case_id, now)).case
            if not can(user, change.action, department=case.department):
                raise Forbidden
            if change is APPROVE and case.status is Status.PENDING_APPROVAL:
                # A retired source means the answer must be looked at again, whatever was sent.
                if await draft_is_stale(repo, case) and not sources_rechecked:
                    raise StaleDraft
            moved = await repo.change_status(
                case_id,
                from_statuses=change.from_statuses,
                to=change.to,
                department=case.department,  # what permission was decided on
                resolution=resolution if change.to is Status.RESOLVED else None,
                now=now,
            )
            if not moved:
                raise InvalidState
            await repo.add_event(case_id, user.uid, change.event, now)
            if change.notify:
                await repo.notify(case_id, change.notify, now)
            return await load_detail(repo, user, case_id, now)

    async def rate(self, user: User, case_id: UUID, rating: int, comment: str | None) -> Rating:
        async with self._store.transaction() as repo:
            now = self._clock()
            found = await load_detail(repo, user, case_id, now)
            if not can(user, Action.RATE, reporter_uids=found.reporter_uids):
                raise Forbidden
            saved = await repo.add_rating(case_id, user.uid, rating, comment, now)
            if saved is None:
                raise InvalidState
            await repo.add_event(case_id, user.uid, "rated", now)
            return saved

    async def set_priority(self, user: User, case_id: UUID, priority: Priority) -> CaseDetail:
        async with self._store.transaction() as repo:
            now = self._clock()
            case = (await load_detail(repo, user, case_id, now)).case
            if not can(user, Action.SET_PRIORITY, department=case.department):
                raise Forbidden
            if case.type is not cases.CaseType.PROBLEM or case.status is Status.RESOLVED:
                raise InvalidState
            if priority is not case.priority:  # a repeat changes nothing and logs nothing
                deadline = cases.deadline_for(priority, case.clock_started_at)
                if not await repo.set_priority(case, priority, deadline, now):
                    raise InvalidState
                change = {"from": case.priority.value, "to": priority.value}
                await repo.add_event(case_id, user.uid, "priority_changed", now, change)
            return await load_detail(repo, user, case_id, now)

    async def reassign(self, user: User, case_id: UUID, department: str) -> CaseDetail:
        async with self._store.transaction() as repo:
            now = self._clock()
            case = (await load_detail(repo, user, case_id, now)).case
            if not can(user, Action.REASSIGN, department=case.department):
                raise Forbidden
            if not await repo.reassign(case, department, now):
                raise InvalidState
            change = {"from": case.department, "to": department}
            await repo.add_event(case_id, user.uid, "reassigned", now, change)
            await repo.notify(case_id, Kind.ASSIGNED, now)
            return await load_detail(repo, user, case_id, now)

    async def dispute(self, user: User, case_id: UUID, reason: str) -> CaseDetail:
        async with self._store.transaction() as repo:
            now = self._clock()
            found = await load_detail(repo, user, case_id, now)
            if not can(user, Action.DISPUTE, reporter_uids=found.reporter_uids):
                raise Forbidden
            case = found.case
            if not cases.can_dispute(case, disputed=found.dispute is not None, now=now):
                raise InvalidState
            deadline = cases.deadline_for(case.priority, now)
            if not await repo.reopen(case, deadline, now):
                raise InvalidState
            await repo.add_dispute(case_id, user.uid, reason, now)
            await repo.clear_ratings(case_id)  # reporters rate the final fix
            await repo.retire_precedent(case_id, now)  # the fix it describes did not hold
            await repo.add_event(case_id, user.uid, "disputed", now)
            await repo.notify(case_id, Kind.DISPUTED, now)
            return await load_detail(repo, user, case_id, now)

    async def split(self, user: User, case_id: UUID, report_id: UUID) -> CaseDetail:
        """Move a wrongly merged report into a case of its own."""
        async with self._store.transaction() as repo:
            now = self._clock()
            case = (await load_detail(repo, user, case_id, now)).case
            if not can(user, Action.SPLIT, department=case.department):
                raise Forbidden
            if not await repo.lock_unresolved(case_id):
                raise InvalidState
            reports = await repo.reports(case_id)  # read under the lock
            moved = next((r for r in reports if r.id == report_id), None)
            if moved is None:
                raise ReportNotFound
            if len(reports) < 2:
                raise InvalidState
            report = NewReport(
                case.type,
                case.department,
                moved.ward or case.ward,
                moved.description,
                moved.latitude,
                moved.longitude,
            )
            # Its reporter has waited since they sent it.
            new_id = await create_case(repo, report, moved.created_at)
            await repo.move_report(report_id, case_id, new_id)
            await repo.add_event(case_id, user.uid, "split", now)
            await repo.add_event(new_id, user.uid, "split", now)
            await repo.queue_triage(new_id, now)
            if moved is reports[0] and case.draft_answer is not None:
                await repo.restart_draft(case_id, now)  # the draft answered this report
            await repo.notify(new_id, Kind.SUBMITTED, now)
            await repo.notify(new_id, Kind.ASSIGNED, now)
            return await load_detail(repo, user, case_id, now)

    async def write_precedent(self, user: User, case_id: UUID, note: str) -> CaseDetail:
        async with self._store.transaction() as repo:
            now = self._clock()
            case = (await load_detail(repo, user, case_id, now)).case
            question = case.type is cases.CaseType.QUESTION
            decides = Action.APPROVE_ANSWER if question else Action.RESOLVE
            if not can(user, decides, department=case.department):
                raise Forbidden
            precedents.check_note(note, [r.description for r in await repo.reports(case_id)])
            if await repo.add_precedent(case_id, user.uid, note, now) is None:
                raise InvalidState
            await repo.add_event(case_id, user.uid, "precedent_added", now)
            return await load_detail(repo, user, case_id, now)
