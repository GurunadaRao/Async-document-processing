"""What the case services need from storage. `adapters/case_repo.py` provides it."""

import builtins
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.domain.cases import (
    Case,
    CaseCounts,
    CaseType,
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
from app.domain.documents import Claim, Document, FoundPassage, NewDocument, StoredPassage
from app.domain.drafts import Draft
from app.domain.duplicates import Candidate
from app.domain.ingestion import Page, Passage
from app.domain.notifications import Audience, Kind, Notification
from app.domain.policy import Scope
from app.domain.precedents import Precedent, PrecedentClaim
from app.domain.push import PendingPush, PushResult
from app.domain.triage import Classification, TriageClaim, TriageRun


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
        self,
        case_id: UUID,
        uid: str,
        key: UUID,
        report: NewReport,
        now: datetime,
        photo_key: str | None = None,
    ) -> UUID: ...
    async def add_embedding(self, report_id: UUID, vector: list[float], model: str) -> None: ...
    async def lock_matching(self, case_type: CaseType, department: str) -> None:
        """Held to the end of the transaction, so like reports are matched one at a time."""
        ...

    async def duplicate_candidates(
        self, case_type: CaseType, department: str, model: str
    ) -> list[Candidate]: ...
    async def lock_unresolved(self, case_id: UUID) -> bool:
        """False if it is resolved; else holds the case until the transaction ends."""
        ...

    async def boost_priority(
        self, case_id: UUID, priority: Priority, deadline_at: datetime, now: datetime
    ) -> bool:
        """False if the case has had its one rise."""
        ...

    async def move_report(self, report_id: UUID, from_case: UUID, to_case: UUID) -> None: ...
    async def restart_draft(self, case_id: UUID, now: datetime) -> None:
        """Forget the draft and queue a new one."""
        ...

    async def notify_one(self, uid: str, case_id: UUID, kind: Kind, now: datetime) -> None: ...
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
        detail: Mapping[str, object] | None = None,
    ) -> None: ...
    async def notify(
        self, case_id: UUID, kind: Kind, now: datetime, audience: Audience | None = None
    ) -> None:
        """One each for those the audience names; the kind's own audience unless given."""
        ...

    async def open_problem_counts(self) -> dict[str, int]:
        """Unresolved problem cases in each department."""
        ...

    async def escalation_candidates(self) -> list[Case]:
        """Unresolved problem cases that have a level left."""
        ...

    async def escalate(self, case: Case, level: int, now: datetime) -> bool:
        """False if the case was resolved, moved on a level or changed deadline meanwhile."""
        ...

    async def record_job_run(self, name: str, now: datetime) -> None: ...
    async def queue_triage(self, case_id: UUID, now: datetime) -> None: ...
    async def triage_run(self, case_id: UUID) -> TriageRun | None: ...

    async def lock_live_sources(self, ids: builtins.list[UUID]) -> int:
        """How many of these documents and precedents are live; holds those so."""
        ...

    async def add_precedent(
        self, case_id: UUID, uid: str, note: str, now: datetime
    ) -> Precedent | None:
        """None unless the case is resolved and has no precedent that works or may yet."""
        ...

    async def precedent(self, case_id: UUID) -> Precedent | None:
        """The one not retired."""
        ...

    async def retire_precedent(self, case_id: UUID, now: datetime) -> None: ...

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
        escalated: bool = False,
    ) -> list[ListedCase]: ...
    async def case_counts(self, uid: str, scope: Scope, now: datetime) -> CaseCounts: ...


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
    async def passages(self, document_id: UUID) -> builtins.list[StoredPassage]: ...
    async def retry(self, document_id: UUID, now: datetime) -> bool:
        """False unless failed. Raises DuplicateDocument if the file is live again."""
        ...

    async def retire(self, document_id: UUID, now: datetime) -> bool:
        """False if it is already retired."""
        ...

    async def add_event(
        self, document_id: UUID, actor_uid: str, action: str, now: datetime
    ) -> None: ...


class DocumentStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[DocumentRepository]: ...


class IngestionRepository(Protocol):
    """Each method that takes a claim does nothing once the claim is no longer current."""

    async def fail_exhausted(self, now: datetime) -> None: ...
    async def claim(self, now: datetime, lease_until: datetime) -> Claim | None: ...
    async def storage_key(self, document_id: UUID) -> str: ...
    async def renew(self, claim: Claim, lease_until: datetime) -> bool: ...
    async def release(self, claim: Claim, retry_after: datetime, now: datetime) -> None:
        """Back to the queue without using up the attempt."""
        ...

    async def fail_attempt(
        self, claim: Claim, error: str, retry_after: datetime, now: datetime
    ) -> None:
        """Back to the queue, or failed if this was the third attempt."""
        ...

    async def publish(
        self,
        claim: Claim,
        passages: list[Passage],
        vectors: list[list[float]],
        model: str,
        now: datetime,
    ) -> bool:
        """Mark ready, save the passages and retire what this replaces, all or nothing."""
        ...


class IngestionStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[IngestionRepository]: ...


class Parser(Protocol):
    async def parse(self, content: bytes, content_type: str) -> list[Page]:
        """Raises UnreadableDocument."""
        ...


class ObjectStore(Protocol):
    """Every call may raise StorageUnavailable."""

    def presign_put(self, key: str, content_type: str, size: int, seconds: int) -> str: ...
    def presign_get(self, key: str, seconds: int) -> str: ...
    async def size(self, key: str) -> int | None: ...
    async def get(self, key: str) -> bytes: ...
    async def put(self, key: str, content: bytes, content_type: str) -> None: ...
    async def delete(self, key: str) -> None: ...


class Embedder(Protocol):
    model: str

    async def embed_passages(self, title: str, texts: list[str]) -> list[list[float]]:
        """Raises ProviderBusy or ProviderFailed."""
        ...

    async def embed_query(self, text: str) -> list[float]:
        """Raises ProviderBusy or ProviderFailed."""
        ...

    async def embed_reports(self, texts: list[str]) -> list[list[float]]:
        """To compare reports with each other. Raises ProviderBusy or ProviderFailed."""
        ...


class PassageSearch(Protocol):
    async def nearest(self, vector: list[float], model: str, limit: int) -> list[FoundPassage]:
        """From live documents only, nearest first."""
        ...


class NotificationStore(Protocol):
    async def list(self, uid: str, before: int | None, limit: int) -> list[Notification]: ...
    async def unread(self, uid: str) -> int: ...
    async def mark_read(self, uid: str, notification_id: int, now: datetime) -> bool: ...


class PushStore(Protocol):
    async def register(self, uid: str, token: str, now: datetime, keep: int) -> None: ...
    async def remove(self, uid: str, token: str) -> None: ...
    async def remove_all(self, uid: str) -> None: ...
    async def drop(self, token: str) -> None: ...
    async def tokens(self, uid: str) -> list[str]: ...
    async def claim(self, now: datetime, retry_at: datetime, limit: int) -> list[PendingPush]: ...
    async def mark_pushed(self, notification_id: int, now: datetime) -> None: ...


class Pusher(Protocol):
    async def send(self, tokens: list[str], data: dict[str, str]) -> PushResult: ...


class TriageRepository(CaseRepository, Protocol):
    """Each method that takes a claim does nothing once the claim is no longer current."""

    async def fail_exhausted(self, now: datetime) -> None: ...
    async def claim(self, now: datetime, lease_until: datetime) -> TriageClaim | None:
        """Only for a case that is not resolved."""
        ...

    async def release(self, claim: TriageClaim, retry_after: datetime, now: datetime) -> None:
        """Back to the queue without using up the attempt."""
        ...

    async def fail_attempt(self, claim: TriageClaim, retry_after: datetime, now: datetime) -> None:
        """Back to the queue, or failed if this was the third attempt."""
        ...

    async def save_classification(
        self, claim: TriageClaim, verdict: Classification | None, now: datetime
    ) -> bool: ...
    async def mark_boosted(self, case_id: UUID) -> None: ...
    async def finish(self, claim: TriageClaim, draft: Draft | None, now: datetime) -> bool:
        """Done, with the draft if there is one. False, saving nothing, if overtaken."""
        ...


class TriageStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[TriageRepository]: ...


class Drafter(Protocol):
    async def generate(self, instructions: str, content: str, schema: dict[str, Any]) -> object:
        """The model's JSON reply, unchecked. Raises ProviderBusy or ProviderFailed."""
        ...


class PrecedentRepository(Protocol):
    """Each method that takes a claim does nothing once the claim is no longer current."""

    async def get(self, precedent_id: UUID) -> Precedent | None: ...
    async def list(self, after: Position | None, limit: int) -> builtins.list[Precedent]: ...
    async def retire(self, precedent_id: UUID, uid: str, now: datetime) -> bool:
        """False if it is already retired."""
        ...

    async def fail_exhausted(self, now: datetime) -> None: ...
    async def claim(self, now: datetime, lease_until: datetime) -> PrecedentClaim | None: ...
    async def release(
        self, claim: PrecedentClaim, retry_after: datetime, now: datetime
    ) -> None: ...
    async def fail_attempt(
        self, claim: PrecedentClaim, retry_after: datetime, now: datetime
    ) -> None: ...
    async def publish(
        self, claim: PrecedentClaim, vector: builtins.list[float], model: str, now: datetime
    ) -> bool: ...


class PrecedentStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[PrecedentRepository]: ...
