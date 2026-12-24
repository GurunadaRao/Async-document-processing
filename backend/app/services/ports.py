"""What the case services need from storage. `adapters/case_repo.py` provides it."""

from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.cases import (
    Case,
    Event,
    ListedCase,
    NewReport,
    Position,
    Rating,
    Report,
    Status,
)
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

    async def rating(self, case_id: UUID, uid: str) -> Rating | None: ...
    async def add_rating(
        self, case_id: UUID, uid: str, rating: int, comment: str | None, now: datetime
    ) -> Rating | None:
        """None unless the case is resolved, the user reported it and has not rated it."""
        ...

    async def add_event(
        self, case_id: UUID, actor_uid: str, action: str, now: datetime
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
