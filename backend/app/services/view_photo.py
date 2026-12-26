"""Use case: a short-lived address for one report's photo, for those who may read the report."""

from uuid import UUID

from app.domain.errors import PhotoNotFound
from app.domain.policy import User, View
from app.domain.uploads import DOWNLOAD_LIFETIME
from app.services.ports import ObjectStore
from app.services.read_cases import ReadCases


class ViewPhoto:
    def __init__(self, read_cases: ReadCases, storage: ObjectStore) -> None:
        self._read_cases = read_cases
        self._storage = storage

    async def __call__(self, user: User, case_id: UUID, report_id: UUID) -> str:
        found = await self._read_cases.get(user, case_id)  # asks the policy
        for report in found.reports:
            if report.id != report_id or report.photo_key is None:
                continue
            if found.view is View.CITIZEN and report.reporter_uid != found.caller_uid:
                break
            seconds = int(DOWNLOAD_LIFETIME.total_seconds())
            return self._storage.presign_get(report.photo_key, seconds)
        raise PhotoNotFound
