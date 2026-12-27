"""Admin document routes. All need the admin role; writes need a recent sign-in."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api import cursor
from app.api.auth import require
from app.api.uploads import Slot, Start, slot
from app.domain.documents import MAX_BYTES, Document, DocumentStatus
from app.domain.policy import Action, User
from app.services.manage_documents import ManageDocuments

router = APIRouter(prefix="/v1/admin/documents")

Reader = Annotated[User, Depends(require(Action.MANAGE_DOCUMENTS))]
Writer = Annotated[User, Depends(require(Action.MANAGE_DOCUMENTS, recent_sign_in=True))]


class DocumentBody(BaseModel):
    id: UUID
    filename: str
    status: DocumentStatus
    attempts: int
    error: str | None
    size_bytes: int
    replaces_id: UUID | None
    created_at: datetime


class DocumentList(BaseModel):
    items: list[DocumentBody]
    next_cursor: str | None


def get_manage_documents(request: Request) -> ManageDocuments:
    service: ManageDocuments = request.app.state.manage_documents
    return service


Documents = Annotated[ManageDocuments, Depends(get_manage_documents)]


def _body(document: Document) -> DocumentBody:
    return DocumentBody(**asdict(document))


class DocumentUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    size_bytes: Annotated[int, Field(ge=1)]


class NewDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upload_id: UUID
    filename: Annotated[str, Field(max_length=1000)]
    replaces_id: UUID | None = None


@router.post("/uploads", status_code=201)
async def start_upload(body: DocumentUploadRequest, user: Writer, start: Start) -> Slot:
    # The type is decided later from the file's own bytes, so none is asked for here.
    return slot(start(user, "application/octet-stream", body.size_bytes, MAX_BYTES))


@router.post("", status_code=202)
async def upload(body: NewDocumentRequest, user: Writer, documents: Documents) -> DocumentBody:
    found = await documents.upload(user, body.upload_id, body.filename, body.replaces_id)
    return _body(found)


@router.get("")
async def list_documents(
    user: Reader,
    documents: Documents,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    page: Annotated[str | None, Query(alias="cursor", max_length=200)] = None,
) -> DocumentList:
    after = cursor.decode(page) if page is not None else None
    found = await documents.list(after=after, limit=limit)
    return DocumentList(
        items=[_body(d) for d in found.items],
        next_cursor=cursor.encode(found.next) if found.next else None,
    )


class PassageBody(BaseModel):
    position: int
    page: int | None
    text: str


class DocumentPreview(DocumentBody):
    passages: list[PassageBody]


@router.get("/{document_id}")
async def preview(document_id: UUID, user: Reader, documents: Documents) -> DocumentPreview:
    document, passages = await documents.preview(document_id)
    return DocumentPreview(
        **asdict(document), passages=[PassageBody(**asdict(p)) for p in passages]
    )


@router.post("/{document_id}/retry")
async def retry(document_id: UUID, user: Writer, documents: Documents) -> DocumentBody:
    return _body(await documents.retry(user, document_id))


@router.post("/{document_id}/retire")
async def retire(document_id: UUID, user: Writer, documents: Documents) -> DocumentBody:
    return _body(await documents.retire(user, document_id))
