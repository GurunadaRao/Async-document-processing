"""Signed upload addresses. The file itself never passes through the API."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import require
from app.domain.policy import Action, User
from app.domain.uploads import MAX_PHOTO_BYTES, UploadSlot
from app.services.uploads import StartUpload

router = APIRouter(prefix="/v1/uploads")


class PhotoUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_type: Literal["image/jpeg", "image/png", "image/webp"]
    size_bytes: Annotated[int, Field(ge=1)]


class Slot(BaseModel):
    upload_id: UUID
    url: str
    headers: dict[str, str]
    expires_at: datetime


def slot(found: UploadSlot) -> Slot:
    return Slot(
        upload_id=found.upload_id,
        url=found.url,
        headers=found.headers,
        expires_at=found.expires_at,
    )


def get_start_upload(request: Request) -> StartUpload:
    service: StartUpload = request.app.state.start_upload
    return service


Start = Annotated[StartUpload, Depends(get_start_upload)]


@router.post("/photos", status_code=201)
async def start_photo(
    body: PhotoUploadRequest,
    user: Annotated[User, Depends(require(Action.SUBMIT))],
    start: Start,
) -> Slot:
    return slot(start(user, body.content_type, body.size_bytes, MAX_PHOTO_BYTES))
