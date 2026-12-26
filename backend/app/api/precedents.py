"""Admin precedent routes. All need the admin role; retiring needs a recent sign-in."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api import cursor
from app.api.auth import require
from app.domain.policy import Action, User
from app.services.precedents import ManagePrecedents

router = APIRouter(prefix="/v1/admin/precedents")

Reader = Annotated[User, Depends(require(Action.MANAGE_DOCUMENTS))]
Writer = Annotated[User, Depends(require(Action.MANAGE_DOCUMENTS, recent_sign_in=True))]


class PrecedentBody(BaseModel):
    id: UUID
    department: str
    note: str
    status: str
    created_at: datetime


class PrecedentList(BaseModel):
    items: list[PrecedentBody]
    next_cursor: str | None


def get_manage_precedents(request: Request) -> ManagePrecedents:
    service: ManagePrecedents = request.app.state.manage_precedents
    return service


Precedents = Annotated[ManagePrecedents, Depends(get_manage_precedents)]


@router.get("")
async def list_precedents(
    user: Reader,
    precedents: Precedents,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    page: Annotated[str | None, Query(alias="cursor", max_length=200)] = None,
) -> PrecedentList:
    after = cursor.decode(page) if page is not None else None
    found = await precedents.list(after, limit)
    return PrecedentList(
        items=[PrecedentBody(**asdict(p)) for p in found.items],
        next_cursor=cursor.encode(found.next) if found.next else None,
    )


@router.post("/{precedent_id}/retire")
async def retire(precedent_id: UUID, user: Writer, precedents: Precedents) -> PrecedentBody:
    return PrecedentBody(**asdict(await precedents.retire(user, precedent_id)))
