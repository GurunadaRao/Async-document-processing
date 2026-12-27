"""Use cases: list cases and open one. The policy module decides what the caller gets."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from app.domain.cases import (
    Case,
    CaseCounts,
    CaseType,
    Dispute,
    Event,
    ListedCase,
    Position,
    Rating,
    Report,
    Status,
    is_at_risk,
    is_overdue,
)
from app.domain.drafts import cited_sources
from app.domain.errors import CaseNotFound
from app.domain.lifecycle import allowed_actions
from app.domain.policy import Action, User, View, can, case_scope, view_as
from app.domain.precedents import Precedent
from app.domain.triage import TriageRun, severity
from app.services.ports import CaseRepository, CaseStore


@dataclass(frozen=True)
class CaseDetail:
    view: View
    case: Case
    reports: list[Report]  # a citizen view holds only the caller's own
    events: list[Event]  # staff view only
    overdue: bool
    reporter_uids: frozenset[str]
    my_rating: Rating | None
    allowed_actions: list[str]
    dispute: Dispute | None  # the reason is for the staff view only
    caller_uid: str
    at_risk: bool  # staff view only
    may_see_draft: bool  # who may approve the answer, or for a problem resolve it
    draft_state: str | None  # waiting, ready, none or failed, while a draft is possible
    draft_stale: bool  # it cites a document that is no longer live
    triage: TriageRun | None  # staff view only
    severity: int | None
    precedent: Precedent | None  # staff view only


@dataclass(frozen=True)
class Page:
    items: list[ListedCase]
    next: Position | None


async def _at_risk(repo: CaseRepository, case: Case, now: datetime) -> bool:
    counts = await repo.open_problem_counts()
    return is_at_risk(
        case.type,
        case.status,
        case.clock_started_at,
        case.deadline_at,
        counts.get(case.department, 0),
        now,
    )


async def draft_is_stale(repo: CaseRepository, case: Case) -> bool:
    """Also holds the cited documents live until the transaction ends."""
    cited = cited_sources(case.draft_citations)
    return bool(cited) and await repo.lock_live_sources(cited) < len(cited)


def _draft_state(case: Case, run: TriageRun | None) -> str | None:
    if case.status is Status.RESOLVED:
        return None
    if case.draft_answer is not None:
        return "ready"
    # A problem gets a draft only if triage judged it routine.
    if case.type is CaseType.PROBLEM and not (run and run.routine):
        return None
    status = run.status if run else "queued"
    return {"done": "none", "failed": "failed"}.get(status, "waiting")


def _marked(row: ListedCase, counts: dict[str, int], now: datetime) -> ListedCase:
    if not row.in_scope:
        return row
    assert row.clock_started_at is not None and row.deadline_at is not None
    risk = is_at_risk(
        row.type,
        row.status,
        row.clock_started_at,
        row.deadline_at,
        counts.get(row.department, 0),
        now,
    )
    return replace(row, at_risk=risk)


async def load_detail(repo: CaseRepository, user: User, case_id: UUID, now: datetime) -> CaseDetail:
    """What this user may see of the case. CaseNotFound if nothing."""
    case = await repo.get_case(case_id)
    if case is None:
        raise CaseNotFound
    reports = await repo.reports(case_id)
    reporters = frozenset(r.reporter_uid for r in reports)
    view = view_as(user, case.department, reporters)
    if view is None:
        raise CaseNotFound
    events: list[Event] = []
    dispute = await repo.dispute(case_id)
    if view is View.STAFF:
        events = await repo.events(case_id)
    else:
        reports = [r for r in reports if r.reporter_uid == user.uid]
    rating = await repo.rating(case_id, user.uid) if user.uid in reporters else None
    precedent = await repo.precedent(case_id) if view is View.STAFF else None
    decides = Action.APPROVE_ANSWER if case.type is CaseType.QUESTION else Action.RESOLVE
    may_see_draft = view is View.STAFF and can(user, decides, department=case.department)
    run = await repo.triage_run(case_id) if view is View.STAFF else None
    score = None
    if run and run.urgency:
        score = severity(run.urgency, len(reporters))
    return CaseDetail(
        view,
        case,
        reports,
        events,
        overdue=is_overdue(case, now),
        reporter_uids=reporters,
        my_rating=rating,
        allowed_actions=allowed_actions(
            user,
            case,
            reporters,
            rated=rating is not None,
            disputed=dispute is not None,
            reports=len(reports),
            has_precedent=precedent is not None and precedent.status != "failed",
            now=now,
        ),
        dispute=dispute,
        caller_uid=user.uid,
        at_risk=view is View.STAFF and await _at_risk(repo, case, now),
        may_see_draft=may_see_draft,
        draft_state=_draft_state(case, run) if may_see_draft else None,
        draft_stale=may_see_draft
        and case.status is not Status.RESOLVED
        and await draft_is_stale(repo, case),
        triage=run,
        severity=score,
        precedent=precedent,
    )


class ReadCases:
    def __init__(self, store: CaseStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def get(self, user: User, case_id: UUID) -> CaseDetail:
        async with self._store.transaction() as repo:
            return await load_detail(repo, user, case_id, self._clock())

    async def counts(self, user: User) -> CaseCounts:
        async with self._store.transaction() as repo:
            return await repo.case_counts(user.uid, case_scope(user), self._clock())

    async def list(
        self,
        user: User,
        *,
        status: Status | None,
        after: Position | None,
        limit: int,
        escalated: bool = False,
    ) -> Page:
        async with self._store.transaction() as repo:
            now = self._clock()
            found = await repo.list_cases(
                user.uid,
                case_scope(user),
                status=status,
                after=after,
                limit=limit + 1,  # one extra shows whether another page exists
                now=now,
                escalated=escalated,
            )
            counts = await repo.open_problem_counts()
        items = [_marked(row, counts, now) for row in found[:limit]]
        more = len(found) > limit
        return Page(items, Position(items[-1].created_at, items[-1].id) if more else None)
