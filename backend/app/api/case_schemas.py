"""Case requests and responses. Citizen and staff models are separate on purpose."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.domain.cases import CaseType, Priority, Status
from app.domain.departments import DEPARTMENTS, UNASSIGNED
from app.domain.precedents import MAX_NOTE, MIN_NOTE


def _storable(value: str) -> str:
    """PostgreSQL refuses NUL, and a lone surrogate cannot be encoded."""
    if "\x00" in value:
        raise ValueError("contains a character that cannot be stored")
    value.encode()
    return value


def _department(value: str) -> str:
    if value not in (*DEPARTMENTS, UNASSIGNED):
        raise ValueError("unknown department")
    return value


def _assignable(value: str) -> str:
    """A case cannot be moved back to Unassigned."""
    if value not in DEPARTMENTS:
        raise ValueError("unknown department")
    return value


Note = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=MIN_NOTE, max_length=MAX_NOTE),
    AfterValidator(_storable),
]


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    photo_upload_id: UUID | None = None
    type: CaseType
    department: Annotated[str, AfterValidator(_department)]
    ward: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
        AfterValidator(_storable),
    ]
    description: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=3, max_length=4000),
        AfterValidator(_storable),
    ]
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates_come_together(self) -> "SubmitRequest":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude come together")
        return self


Answer = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=4000),
    AfterValidator(_storable),
]


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: Answer


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Answer
    sources_rechecked: bool = False  # required when the draft cites a retired document


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5, strict=True)
    comment: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, max_length=1000),
            AfterValidator(_storable),
        ]
        | None
    ) = None


class PriorityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: Priority


class ReassignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department: Annotated[str, AfterValidator(_assignable)]


class DisputeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=3, max_length=1000),
        AfterValidator(_storable),
    ]


class OwnReport(BaseModel):
    id: UUID  # to see its photo, and for staff to split it off
    has_photo: bool
    description: str
    latitude: float | None
    longitude: float | None
    created_at: datetime


class StaffReport(OwnReport):
    pass


class Rating(BaseModel):
    rating: int
    comment: str | None
    created_at: datetime


class CaseEvent(BaseModel):
    action: str
    actor: Literal["officer", "reporter", "system"]
    detail: dict[str, Any]
    created_at: datetime


class Dispute(BaseModel):
    reason: str
    created_at: datetime


class PhotoLink(BaseModel):
    url: str  # works for a few minutes


class CitizenCase(BaseModel):
    id: UUID
    tracking_id: str
    type: CaseType
    department: str
    status: Status
    ward: str
    created_at: datetime
    resolution: str | None
    my_reports: list[OwnReport]
    my_rating: Rating | None
    can_dispute: bool


class SubmittedCase(CitizenCase):
    merged: bool = False  # it joined a case that was already open


class Triage(BaseModel):
    state: Literal["waiting", "done", "failed", "skipped"]  # skipped: resolved first
    suggested_department: str | None
    route: Literal["routine", "site_visit"] | None
    urgency: Priority | None
    reason: str | None
    severity: int | None


class CasePrecedent(BaseModel):
    note: str
    status: str


class PrecedentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note
    confirmed: Literal[True]  # it names no person, address or contact detail


class StaffCase(BaseModel):
    id: UUID
    tracking_id: str
    type: CaseType
    department: str
    status: Status
    ward: str
    created_at: datetime
    resolution: str | None
    priority: Priority
    deadline_at: datetime
    overdue: bool
    at_risk: bool
    escalation_level: int
    report_count: int
    reports: list[StaffReport]  # every report's text and place, never who sent it
    draft_answer: str | None
    draft_citations: Any
    draft_state: str | None
    draft_stale: bool
    triage: Triage | None
    precedent: CasePrecedent | None
    events: list[CaseEvent]
    dispute: Dispute | None
    allowed_actions: list[str]


class CitizenItem(BaseModel):
    id: UUID
    tracking_id: str
    type: CaseType
    department: str
    status: Status
    ward: str
    created_at: datetime
    resolution: str | None
    excerpt: str


class StaffItem(BaseModel):
    id: UUID
    tracking_id: str
    type: CaseType
    department: str
    status: Status
    ward: str
    created_at: datetime
    resolution: str | None
    excerpt: str
    priority: Priority
    deadline_at: datetime
    overdue: bool
    at_risk: bool
    escalation_level: int
    report_count: int


class CaseSummary(BaseModel):
    by_status: dict[Status, int]
    overdue: int | None
    escalated: int | None


class CaseList(BaseModel):
    items: list[StaffItem | CitizenItem]
    next_cursor: str | None


class Passage(BaseModel):
    kind: str  # document or precedent
    document_id: UUID
    filename: str
    page: int | None
    text: str


class PassageList(BaseModel):
    items: list[Passage]
