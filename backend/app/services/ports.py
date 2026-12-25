"""What the case services need from storage. `adapters/case_repo.py` provides it."""

from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.cases import (
    Case,
    Dispute,
    Event,
    ListedCase,
    NewReport,
    Position,
    Priority,
    Rating,
    Report,
    Status,
)
from app.domain.documents import Document, NewDocument
from app.domain.policy import Scope


class CaseRepository(Protocol):
    """One transaction's view of the cases."""

    async def lock_reporter(self, uid: str) -> None: ...
    async def case_for_key(self, uid: str, key: UUID) -> UUID | None: ...
    async def report_times_since(self, uid: str, since: datetime) -> list[datetime]: ...
    async def create_case(
        self,
        report: NewReport,
        *,
        tracking_id: str,
        status: Status,
        deadline_at: datetime,
        now: datetime,
    ) -> UUID | None:
        """None if the tracking id is taken."""
        ...

    async def add_report(
        self, case_id: UUID, uid: str, key: UUID, report: NewReport, now: datetime
    ) -> None: ...
    async def change_status(
        self,
        case_id: UUID,
        *,
        from_statuses: tuple[Status, ...],
        to: Status,
        department: str,
        resolution: str | None,
        now: datetime,
    ) -> bool:
        """False if the case no longer has one of these statuses and this department."""
        ...

    async def set_priority(
        self, case: Case, priority: Priority, deadline_at: datetime, now: datetime
    ) -> bool:
        """False if the case is resolved or its priority or department has changed."""
        ...

    async def reassign(self, case: Case, department: str, now: datetime) -> bool:
        """False if the case is resolved or has moved department."""
        ...

    async def reopen(self, case: Case, deadline_at: datetime, now: datetime) -> bool:
        """For a dispute. False unless the case is still a resolved problem."""
        ...

    async def add_dispute(self, case_id: UUID, uid: str, reason: str, now: datetime) -> None: ...
    async def dispute(self, case_id: UUID) -> Dispute | None: ...
    async def clear_ratings(self, case_id: UUID) -> None: ...
    async def rating(self, case_id: UUID, uid: str) -> Rating | None: ...
    async def add_rating(
        self, case_id: UUID, uid: str, rating: int, comment: str | None, now: datetime
    ) -> Rating | None:
        """None unless the case is resolved, the user reported it and has not rated it."""
        ...

    async def add_event(
        self,
        case_id: UUID,
        actor_uid: str,
        action: str,
        now: datetime,
        detail: dict[str, str] | None = None,
    ) -> None: ...
    async def get_case(self, case_id: UUID) -> Case | None: ...
    async def reports(self, case_id: UUID) -> list[Report]: ...
    async def events(self, case_id: UUID) -> list[Event]: ...
    async def list_cases(
        self,
        uid: str,
        scope: Scope,
        *,
        status: Status | None,
        after: Position | None,
        limit: int,
        now: datetime,
    ) -> list[ListedCase]: ...


class CaseStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[CaseRepository]:
        """Commits on success. Raises DatabaseUnavailable."""
        ...


class DocumentRepository(Protocol):
    async def lock_ready(self, document_id: UUID) -> bool:
        """True if the document is ready; holds it so until the transaction ends."""
        ...

    async def add(self, new: NewDocument, uid: str, now: datetime) -> Document:
        """Raises DuplicateDocument for a file, or a replacement, that is already live."""
        ...

    async def get(self, document_id: UUID) -> Document | None: ...
    async def list(self, after: Position | None, limit: int) -> list[Document]: ...
    async def retire(self, document_id: UUID, now: datetime) -> bool:
        """False if it is already retired."""
        ...

    async def add_event(
        self, document_id: UUID, actor_uid: str, action: str, now: datetime
    ) -> None: ...


class DocumentStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[DocumentRepository]: ...
