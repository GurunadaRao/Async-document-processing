"""Case routes. Translation only: the services and the policy module decide."""

from dataclasses import asdict
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api import cursor
from app.api.auth import CurrentUser, require
from app.api.case_schemas import (
    CaseEvent,
    CaseList,
    CitizenCase,
    CitizenItem,
    OwnReport,
    StaffCase,
    StaffItem,
    SubmitRequest,
    SubmittedCase,
)
from app.domain.cases import Case, Event, ListedCase, NewReport, Report, Status
from app.domain.policy import Action, User, View
from app.services.read_cases import CaseDetail, ReadCases
from app.services.submit_case import SubmitCase

router = APIRouter(prefix="/v1/cases")
_REPORTER_EVENTS = frozenset({"submitted", "disputed", "rated"})


def get_submit_case(request: Request) -> SubmitCase:
    service: SubmitCase = request.app.state.submit_case
    return service


def get_read_cases(request: Request) -> ReadCases:
    service: ReadCases = request.app.state.read_cases
    return service


def _own(report: Report) -> OwnReport:
    return OwnReport(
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


def _detail(found: CaseDetail) -> CitizenCase | StaffCase:
    case = found.case
    reports = [_own(r) for r in found.reports]
    if found.view is View.CITIZEN:
        return CitizenCase.model_validate(_common(case) | {"my_reports": reports})
    return StaffCase.model_validate(
        _common(case)
        | {
            "priority": case.priority,
            "deadline_at": case.deadline_at,
            "overdue": found.overdue,
            "escalation_level": case.escalation_level,
            "report_count": len(reports),
            "reports": reports,
            "draft_answer": case.draft_answer,
            "draft_citations": case.draft_citations,
            "events": [_event(e) for e in found.events],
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
    result = await submit_case(user, idempotency_key, NewReport(**body.model_dump()))
    if not result.created:
        response.status_code = 200
    reports = [_own(r) for r in result.own_reports]
    return SubmittedCase.model_validate(_common(result.case) | {"my_reports": reports})


@router.get("")
async def list_cases(
    user: CurrentUser,
    read_cases: Annotated[ReadCases, Depends(get_read_cases)],
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    page: Annotated[str | None, Query(alias="cursor", max_length=200)] = None,
) -> CaseList:
    after = cursor.decode(page) if page is not None else None
    found = await read_cases.list(user, status=status, after=after, limit=limit)
    return CaseList(
        items=[_item(row) for row in found.items],
        next_cursor=cursor.encode(found.next) if found.next else None,
    )


@router.get("/{case_id}")
async def get_case(
    case_id: UUID,
    user: CurrentUser,
    read_cases: Annotated[ReadCases, Depends(get_read_cases)],
) -> StaffCase | CitizenCase:
    return _detail(await read_cases.get(user, case_id))
