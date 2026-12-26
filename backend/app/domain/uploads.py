"""Direct uploads: the browser sends a file straight to object storage with a signed address."""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

UPLOAD_LIFETIME = timedelta(minutes=10)
DOWNLOAD_LIFETIME = timedelta(minutes=5)
MAX_PHOTO_BYTES = 8 * 1024 * 1024
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp")
STAGING = "staging/"  # the bucket deletes what is left here after a day


@dataclass(frozen=True)
class UploadSlot:
    upload_id: UUID
    url: str
    headers: dict[str, str]  # the browser must send exactly these
    expires_at: datetime


def staging_key(uid: str, upload_id: UUID) -> str:
    """Holds the uploader, so nobody else can finish an upload by learning its id."""
    return f"{STAGING}{hashlib.sha256(uid.encode()).hexdigest()}/{upload_id}"
