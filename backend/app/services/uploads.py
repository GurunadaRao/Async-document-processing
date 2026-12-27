"""Use cases: hand out a signed upload address, and read back what was uploaded."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from app.domain.errors import FileTooLarge, UploadNotFound
from app.domain.policy import User
from app.domain.uploads import UPLOAD_LIFETIME, UploadSlot, staging_key
from app.services.ports import ObjectStore


class StartUpload:
    def __init__(self, storage: ObjectStore, clock: Callable[[], datetime]) -> None:
        self._storage = storage
        self._clock = clock

    def __call__(self, user: User, content_type: str, size: int, limit: int) -> UploadSlot:
        if size > limit:
            raise FileTooLarge
        upload_id = uuid4()
        url = self._storage.presign_put(
            staging_key(user.uid, upload_id),
            content_type,
            size,
            int(UPLOAD_LIFETIME.total_seconds()),
        )
        headers = {"Content-Type": content_type}
        return UploadSlot(upload_id, url, headers, self._clock() + UPLOAD_LIFETIME)


async def read_staged(storage: ObjectStore, uid: str, upload_id: UUID, limit: int) -> bytes:
    """The caller's own upload. Checked here too: the signed address is not the only guard."""
    key = staging_key(uid, upload_id)
    size = await storage.size(key)
    if size is None:
        raise UploadNotFound
    if size > limit:
        await storage.delete(key)
        raise FileTooLarge
    return await storage.get(key)
