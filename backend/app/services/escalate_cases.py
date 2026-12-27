"""Use case: move late and at-risk cases up a level. Repeated or overlapping runs are harmless."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from app.domain.cases import is_at_risk, next_escalation
from app.domain.notifications import ESCALATION_AUDIENCE, Kind
from app.services.ports import CaseStore


class EscalateCases:
    def __init__(self, store: CaseStore, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    async def __call__(self) -> dict[int, int]:
        """How many cases reached each level."""
        reached = {1: 0, 2: 0}
        async with self._store.transaction() as repo:
            now = self._clock()
            counts = await repo.open_problem_counts()
            for case in await repo.escalation_candidates():
                risk = is_at_risk(
                    case.type,
                    case.status,
                    case.clock_started_at,
                    case.deadline_at,
                    counts.get(case.department, 0),
                    now,
                )
                # A case found very late goes through level 1 and then level 2 in one run.
                while level := next_escalation(
                    case.escalation_level, at_risk=risk, deadline_at=case.deadline_at, now=now
                ):
                    if not await repo.escalate(case, level, now):
                        break
                    await repo.add_event(case.id, "system", "escalated", now, {"level": level})
                    await repo.notify(case.id, Kind.ESCALATED, now, ESCALATION_AUDIENCE[level])
                    reached[level] += 1
                    case = replace(case, escalation_level=level)
            await repo.record_job_run("escalate", now)
        return reached
