"""Use case: the passages of official documents that bear on a case, for an officer."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from app.domain.documents import FoundPassage
from app.domain.errors import Forbidden, ProviderBusy, ProviderFailed, SearchUnavailable
from app.domain.ingestion import redact
from app.domain.policy import Action, User, can
from app.services.ports import CaseStore, Embedder, PassageSearch
from app.services.read_cases import load_detail

LIMIT = 5


class FindPassages:
    def __init__(
        self,
        cases: CaseStore,
        search: PassageSearch,
        embedder: Embedder | None,  # None while AI is off
        clock: Callable[[], datetime],
    ) -> None:
        self._cases = cases
        self._search = search
        self._embedder = embedder
        self._clock = clock

    async def __call__(self, user: User, case_id: UUID) -> list[FoundPassage]:
        async with self._cases.transaction() as repo:
            found = await load_detail(repo, user, case_id, self._clock())
        if not can(user, Action.ASSIST, department=found.case.department):
            raise Forbidden
        if self._embedder is None:
            raise SearchUnavailable
        # The first report states the problem. No transaction is held while the provider answers.
        question = redact(found.reports[0].description)
        try:
            vector = await self._embedder.embed_query(question)
        except (ProviderBusy, ProviderFailed) as exc:
            raise SearchUnavailable from exc
        return await self._search.nearest(vector, self._embedder.model, LIMIT)
