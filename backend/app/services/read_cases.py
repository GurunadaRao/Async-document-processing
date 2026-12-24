"""Use cases: list cases and open one. The policy module decides what the caller gets."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain.cases import Case, Event, ListedCase, Position, Report, Status, is_overdue
from app.domain.errors import CaseNotFound
from app.domain.policy import User, View, case_scope, view_as
from app.services.ports import CaseStore


@dataclass(frozen=True)
class CaseDetail:
    view: View
    case: Case
    reports: list[Report]  # a citizen view holds only the caller's own
    events: list[Event]  # staff view only
    overdue: bool
    reporter_uids: frozenset[str]


@dataclass(frozen=True)
class Page:
    items: list[ListedCase]
    next: Position | None


class ReadCases:
    def __init__(self, store: CaseStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def get(self, user: User, case_id: UUID) -> CaseDetail:
        async with self._store.transaction() as repo:
            case = await repo.get_case(case_id)
            if case is None:
                raise CaseNotFound
            reports = await repo.reports(case_id)
            reporters = frozenset(r.reporter_uid for r in reports)
            view = view_as(user, case.department, reporters)
            if view is None:
                raise CaseNotFound
            events: list[Event] = []
            if view is View.STAFF:
                events = await repo.events(case_id)
            else:
                reports = [r for r in reports if r.reporter_uid == user.uid]
        return CaseDetail(
            view, case, reports, events, is_overdue(case, self._clock()), reporter_uids=reporters
        )

    async def list(
        self, user: User, *, status: Status | None, after: Position | None, limit: int
    ) -> Page:
        async with self._store.transaction() as repo:
            found = await repo.list_cases(
                user.uid,
                case_scope(user),
                status=status,
                after=after,
                limit=limit + 1,  # one extra shows whether another page exists
                now=self._clock(),
            )
        items = found[:limit]
        more = len(found) > limit
        return Page(items, Position(items[-1].created_at, items[-1].id) if more else None)
