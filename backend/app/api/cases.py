"""Case routes. Translation only: the services and the policy module decide."""

from dataclasses import asdict
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api import cursor
from app.api.auth import CurrentUser, require
from app.api.case_schemas import (
    ApproveRequest,
    CaseEvent,
    CaseList,
    CasePrecedent,
    CaseSummary,
    CitizenCase,
    CitizenItem,
    Dispute,
    DisputeRequest,
    OwnReport,
    Passage,
    PassageList,
    PhotoLink,
    PrecedentRequest,
    PriorityRequest,
    Rating,
    RatingRequest,
    ReassignRequest,
    ResolveRequest,
    StaffCase,
    StaffItem,
    StaffReport,
    SubmitRequest,
    SubmittedCase,
    Triage,
)
from app.domain import lifecycle
from app.domain.cases import Case, Event, ListedCase, NewReport, Report, Status
from app.domain.policy import Action, User, View
from app.services.act_on_case import ActOnCase
from app.services.find_passages import FindPassages
from app.services.read_cases import CaseDetail, ReadCases
from app.services.submit_case import SubmitCase
from app.services.view_photo import ViewPhoto

router = APIRouter(prefix="/v1/cases")
_REPORTER_EVENTS = frozenset({"submitted", "merged", "disputed", "rated"})


def get_submit_case(request: Request) -> SubmitCase:
    service: SubmitCase = request.app.state.submit_case
    return service


def get_read_cases(request: Request) -> ReadCases:
    service: ReadCases = request.app.state.read_cases
    return service


def get_act_on_case(request: Request) -> ActOnCase:
    service: ActOnCase = request.app.state.act_on_case
    return service


Actions = Annotated[ActOnCase, Depends(get_act_on_case)]


def _own(report: Report) -> OwnReport:
    return OwnReport(
        id=report.id,
        has_photo=report.photo_key is not None,
        description=report.description,
        latitude=report.latitude,
        longitude=report.longitude,
        created_at=report.created_at,
    )


def _common(case: Case) -> dict[str, object]:
    return {
        "id": case.id,
        "tracking_id": case.tracking_id,
        "type": case.type,
        "department": case.department,
        "status": case.status,
        "ward": case.ward,
        "created_at": case.created_at,
        "resolution": case.resolution if case.status is Status.RESOLVED else None,
    }


def _event(event: Event) -> CaseEvent:
    actor: Literal["officer", "reporter", "system"] = "officer"
    if event.actor_uid == "system":
        actor = "system"
    elif event.action in _REPORTER_EVENTS:
        actor = "reporter"
    return CaseEvent(
        action=event.action, actor=actor, detail=event.detail, created_at=event.created_at
    )


def _triage(found: CaseDetail) -> Triage | None:
    run = found.triage
    if run is None:
        return None
    state: Literal["waiting", "done", "failed", "skipped"] = "waiting"
    if run.status == "failed":
        state = "failed"
    elif run.status == "done":
        # Only a case resolved before its turn finishes without the model having been asked.
        state = "done" if run.classified else "skipped"
    elif found.case.status is Status.RESOLVED:
        state = "skipped"  # the worker passes over resolved cases; reopening puts it back in line
    route: Literal["routine", "site_visit"] | None = None
    if run.routine is not None:
        route = "routine" if run.routine else "site_visit"
    return Triage(
        state=state,
        suggested_department=run.suggested_department,
        route=route,
        urgency=run.urgency,
        reason=run.reason,
        severity=found.severity,
    )


def _citizen(found: CaseDetail) -> CitizenCase:
    """Only the caller's own reports and rating, even for someone who also has a staff view."""
    own = [_own(r) for r in found.reports if r.reporter_uid == found.caller_uid]
    rating = Rating(**asdict(found.my_rating)) if found.my_rating else None
    return CitizenCase.model_validate(
        _common(found.case)
        | {
            "my_reports": own,
            "my_rating": rating,
            "can_dispute": "dispute" in found.allowed_actions,
        }
    )


def _detail(found: CaseDetail) -> CitizenCase | StaffCase:
    case = found.case
    if found.view is View.CITIZEN:
        return _citizen(found)
    reports = [StaffReport(**_own(r).model_dump()) for r in found.reports]
    return StaffCase.model_validate(
        _common(case)
        | {
            "priority": case.priority,
            "deadline_at": case.deadline_at,
            "overdue": found.overdue,
            "at_risk": found.at_risk,
            "escalation_level": case.escalation_level,
            "report_count": len(reports),
            "reports": reports,
            "draft_answer": case.draft_answer if found.may_see_draft else None,
            "draft_citations": case.draft_citations if found.may_see_draft else None,
            "triage": _triage(found),
            "precedent": (
                CasePrecedent(note=found.precedent.note, status=found.precedent.status)
                if found.precedent
                else None
            ),
            "draft_state": found.draft_state,
            "draft_stale": found.draft_stale,
            "events": [_event(e) for e in found.events],
            "allowed_actions": found.allowed_actions,
            "dispute": Dispute(**asdict(found.dispute)) if found.dispute else None,
        }
    )


def _item(row: ListedCase) -> CitizenItem | StaffItem:
    values = asdict(row)
    model = StaffItem if values.pop("in_scope") else CitizenItem
    return model.model_validate(values)  # CitizenItem ignores the empty staff fields


@router.post("", status_code=201)
async def submit(
    body: SubmitRequest,
    response: Response,
    idempotency_key: Annotated[UUID, Header()],
    user: Annotated[User, Depends(require(Action.SUBMIT))],
    submit_case: Annotated[SubmitCase, Depends(get_submit_case)],
) -> SubmittedCase:
    report = NewReport(**body.model_dump(exclude={"photo_upload_id"}))
    result = await submit_case(user, idempotency_key, report, body.photo_upload_id)
    if not result.created:
        response.status_code = 200
    reports = [_own(r) for r in result.own_reports]
    # A repeated key can return a case that has since been rated; open the case to see that.
    return SubmittedCase.model_validate(
        _common(result.case)
        | {"my_reports": reports, "my_rating": None, "can_dispute": False, "merged": result.merged}
    )


@router.get("")
async def list_cases(
    user: CurrentUser,
    read_cases: Annotated[ReadCases, Depends(get_read_cases)],
    status: Status | None = None,
    escalated: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    page: Annotated[str | None, Query(alias="cursor", max_length=200)] = None,
) -> CaseList:
    after = cursor.decode(page) if page is not None else None
    found = await read_cases.list(
        user, status=status, after=after, limit=limit, escalated=escalated
    )
    return CaseList(
        items=[_item(row) for row in found.items],
        next_cursor=cursor.encode(found.next) if found.next else None,
    )


@router.get("/summary")
async def summary(
    user: CurrentUser, read_cases: Annotated[ReadCases, Depends(get_read_cases)]
) -> CaseSummary:
    counts = await read_cases.counts(user)
    return CaseSummary.model_validate(asdict(counts))


@router.get("/{case_id}")
async def get_case(
    case_id: UUID,
    user: CurrentUser,
    read_cases: Annotated[ReadCases, Depends(get_read_cases)],
) -> StaffCase | CitizenCase:
    return _detail(await read_cases.get(user, case_id))


def get_view_photo(request: Request) -> ViewPhoto:
    service: ViewPhoto = request.app.state.view_photo
    return service


@router.get("/{case_id}/reports/{report_id}/photo")
async def photo(
    case_id: UUID,
    report_id: UUID,
    user: CurrentUser,
    view: Annotated[ViewPhoto, Depends(get_view_photo)],
) -> PhotoLink:
    return PhotoLink(url=await view(user, case_id, report_id))


def get_find_passages(request: Request) -> FindPassages:
    service: FindPassages = request.app.state.find_passages
    return service


@router.get("/{case_id}/passages")
async def passages(
    case_id: UUID,
    user: CurrentUser,
    find: Annotated[FindPassages, Depends(get_find_passages)],
) -> PassageList:
    return PassageList(items=[Passage(**asdict(p)) for p in await find(user, case_id)])


@router.post("/{case_id}/start")
async def start(case_id: UUID, user: CurrentUser, act: Actions) -> StaffCase | CitizenCase:
    return _detail(await act.transition(user, case_id, lifecycle.START))


@router.post("/{case_id}/resolve")
async def resolve(
    case_id: UUID, body: ResolveRequest, user: CurrentUser, act: Actions
) -> StaffCase | CitizenCase:
    return _detail(await act.transition(user, case_id, lifecycle.RESOLVE, body.resolution))


@router.post("/{case_id}/approve")
async def approve(
    case_id: UUID, body: ApproveRequest, user: CurrentUser, act: Actions
) -> StaffCase | CitizenCase:
    done = await act.transition(
        user, case_id, lifecycle.APPROVE, body.answer, sources_rechecked=body.sources_rechecked
    )
    return _detail(done)


@router.post("/{case_id}/rating", status_code=201)
async def rate(case_id: UUID, body: RatingRequest, user: CurrentUser, act: Actions) -> Rating:
    return Rating(**asdict(await act.rate(user, case_id, body.rating, body.comment or None)))


@router.post("/{case_id}/priority")
async def set_priority(
    case_id: UUID, body: PriorityRequest, user: CurrentUser, act: Actions
) -> StaffCase | CitizenCase:
    return _detail(await act.set_priority(user, case_id, body.priority))


@router.post("/{case_id}/reassign")
async def reassign(
    case_id: UUID, body: ReassignRequest, user: CurrentUser, act: Actions
) -> StaffCase | CitizenCase:
    return _detail(await act.reassign(user, case_id, body.department))


@router.post("/{case_id}/dispute")
async def dispute(
    case_id: UUID, body: DisputeRequest, user: CurrentUser, act: Actions
) -> CitizenCase:
    return _citizen(await act.dispute(user, case_id, body.reason))


@router.post("/{case_id}/reports/{report_id}/split")
async def split(
    case_id: UUID, report_id: UUID, user: CurrentUser, act: Actions
) -> StaffCase | CitizenCase:
    return _detail(await act.split(user, case_id, report_id))


@router.post("/{case_id}/precedent", status_code=201)
async def write_precedent(
    case_id: UUID, body: PrecedentRequest, user: CurrentUser, act: Actions
) -> StaffCase | CitizenCase:
    return _detail(await act.write_precedent(user, case_id, body.note))
