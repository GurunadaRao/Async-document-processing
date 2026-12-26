"""Precedent notes: an officer's general account of a fix. No I/O."""

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain.errors import ContactDetail, CopiedText
from app.domain.ingestion import redact

MIN_NOTE = 20
MAX_NOTE = 4000
COPIED_WORDS = 8  # this many words in a row from a report is copying, not writing
_SHORT = 4  # a report shorter than that counts as copied when all of it appears


@dataclass(frozen=True)
class Precedent:
    id: UUID
    department: str
    note: str
    status: str  # queued, processing, ready, failed or retired
    created_at: datetime


@dataclass(frozen=True)
class PrecedentClaim:
    """One attempt at indexing one note."""

    precedent_id: UUID
    attempt: int
    department: str
    note: str


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def check_note(note: str, reports: list[str]) -> None:
    """The note is shared and indexed, so it names no contact and repeats no citizen's words."""
    if redact(note) != note:
        raise ContactDetail
    written = f" {' '.join(_words(note))} "
    for report in reports:
        words = _words(report)
        if len(words) < _SHORT:
            continue
        size = min(COPIED_WORDS, len(words))
        for start in range(len(words) - size + 1):
            if f" {' '.join(words[start : start + size])} " in written:
                raise CopiedText
