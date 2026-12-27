"""A signed-in user's own notifications."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel

from app.api.auth import CurrentUser
from app.domain.errors import BadCursor
from app.services.notifications import Notifications

router = APIRouter(prefix="/v1/notifications")
_MAX_ID = 2**63 - 1


class NotificationBody(BaseModel):
    id: int
    kind: str
    case_id: UUID
    tracking_id: str
    created_at: datetime
    read_at: datetime | None


class NotificationList(BaseModel):
    items: list[NotificationBody]
    next_cursor: str | None
    unread: int


def get_notifications(request: Request) -> Notifications:
    service: Notifications = request.app.state.notifications
    return service


Service = Annotated[Notifications, Depends(get_notifications)]


@router.get("")
async def list_notifications(
    user: CurrentUser,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    page: Annotated[str | None, Query(alias="cursor", max_length=20)] = None,
) -> NotificationList:
    if page is not None and not (page.isascii() and page.isdigit() and int(page) <= _MAX_ID):
        raise BadCursor
    found = await service.list(user, before=None if page is None else int(page), limit=limit)
    return NotificationList(
        items=[NotificationBody(**asdict(n)) for n in found.items],
        next_cursor=None if found.next is None else str(found.next),
        unread=found.unread,
    )


@router.post("/{notification_id}/read", status_code=204)
async def read(
    notification_id: Annotated[int, Path(ge=1, le=_MAX_ID)], user: CurrentUser, service: Service
) -> None:
    await service.mark_read(user, notification_id)
