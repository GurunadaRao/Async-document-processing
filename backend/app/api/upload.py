"""Read one uploaded file, and only after the caller has been authorised.

A route that declares `File()` parameters has its body read before any guard runs, so upload
routes take the request and read it here.
"""

from uuid import UUID

from fastapi import Request
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from app.domain.documents import MAX_BYTES
from app.domain.errors import BadUpload, FileTooLarge

_FORM_OVERHEAD = 64 * 1024  # boundaries, headers and the other fields


async def read_upload(request: Request) -> tuple[str, bytes, UUID | None]:
    """The file's name and bytes, and the document it replaces."""
    declared = request.headers.get("content-length", "")
    # The server never reads past the declared length; without one there is no limit to hold to.
    if not declared.isdecimal():
        raise BadUpload
    if int(declared) > MAX_BYTES + _FORM_OVERHEAD:
        raise FileTooLarge
    try:
        async with request.form(max_files=1, max_fields=1) as form:
            file = form.get("file")
            if not isinstance(file, UploadFile) or set(form) - {"file", "replaces_id"}:
                raise BadUpload
            replaces = form.get("replaces_id")
            try:
                replaces_id = UUID(str(replaces)) if replaces else None
            except ValueError as exc:
                raise BadUpload from exc
            return file.filename or "", await file.read(MAX_BYTES + 1), replaces_id
    except HTTPException as exc:  # Starlette's answer to a malformed form
        raise BadUpload from exc
