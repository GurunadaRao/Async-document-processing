"""Official documents: what may be uploaded. No I/O beyond reading the bytes given."""

import io
import zipfile
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

MAX_BYTES = 10 * 1024 * 1024
MAX_NAME = 255
PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_DOCX_PARTS = {"[Content_Types].xml", "word/document.xml"}


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    RETIRED = "retired"


@dataclass(frozen=True)
class Document:
    id: UUID
    filename: str
    status: DocumentStatus
    attempts: int
    error: str | None
    size_bytes: int
    replaces_id: UUID | None
    created_at: datetime


@dataclass(frozen=True)
class NewDocument:
    filename: str
    content_type: str
    sha256: str
    size_bytes: int
    storage_key: str
    replaces_id: UUID | None


def content_type_of(content: bytes) -> str | None:
    """Decided by the file's own bytes, never by its name or what the sender claims."""
    if content.startswith(b"%PDF-"):
        return PDF
    if not content.startswith(b"PK\x03\x04"):
        return None
    try:
        # Reads the archive's list of names only; nothing is decompressed.
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, NotImplementedError, UnicodeDecodeError):
        return None
    return DOCX if _DOCX_PARTS <= names else None


def clean_filename(name: str) -> str:
    """The last path part, without control characters. Empty if nothing usable is left."""
    last = name.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in last if c.isprintable()).strip()


@dataclass(frozen=True)
class Claim:
    """One attempt at ingesting one document. A later attempt has a higher number."""

    document_id: UUID
    attempt: int
    filename: str
    content_type: str


@dataclass(frozen=True)
class StoredPassage:
    position: int
    page: int | None
    text: str


@dataclass(frozen=True)
class FoundPassage:
    document_id: UUID
    filename: str
    page: int | None
    text: str
    kind: str = "document"  # or "precedent", whose id and title stand in for the file's
    distance: float = 0.0  # cosine distance from the question: smaller is closer
