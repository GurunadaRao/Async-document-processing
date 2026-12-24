"""Use cases: start, resolve, answer and rate a case."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from app.domain.cases import Rating, Status
from app.domain.errors import Forbidden, InvalidState
from app.domain.lifecycle import Transition
from app.domain.policy import Action, User, can
from app.services.ports import CaseStore
from app.services.read_cases import CaseDetail, load_detail


class ActOnCase:
    """Each call: what may they see, may they do it, is the case still in that state."""

    def __init__(self, store: CaseStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def transition(
        self, user: User, case_id: UUID, change: Transition, resolution: str | None = None
    ) -> CaseDetail:
        async with self._store.transaction() as repo:
            now = self._clock()
            case = (await load_detail(repo, user, case_id, now)).case
            if not can(user, change.action, department=case.department):
                raise Forbidden
            moved = await repo.change_status(
                case_id,
                from_statuses=change.from_statuses,
                to=change.to,
                department=case.department,  # what permission was decided on
                resolution=resolution if change.to is Status.RESOLVED else None,
                now=now,
            )
            if not moved:
                raise InvalidState
            await repo.add_event(case_id, user.uid, change.event, now)
            return await load_detail(repo, user, case_id, now)

    async def rate(self, user: User, case_id: UUID, rating: int, comment: str | None) -> Rating:
        async with self._store.transaction() as repo:
            now = self._clock()
            found = await load_detail(repo, user, case_id, now)
            if not can(user, Action.RATE, reporter_uids=found.reporter_uids):
                raise Forbidden
            saved = await repo.add_rating(case_id, user.uid, rating, comment, now)
            if saved is None:
                raise InvalidState
            await repo.add_event(case_id, user.uid, "rated", now)
            return saved
