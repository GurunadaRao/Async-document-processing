"""Browser push: what is sent and how often. No I/O."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

BATCH = 50
ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=5)
MAX_DEVICES = 10  # for each user; the oldest is forgotten
MAX_TOKEN = 4096


@dataclass(frozen=True)
class PendingPush:
    notification_id: int
    uid: str
    case_id: UUID
    tracking_id: str
    kind: str

    def payload(self) -> dict[str, str]:
        """The tracking ID and what happened, never complaint text."""
        return {"case_id": str(self.case_id), "tracking_id": self.tracking_id, "kind": self.kind}


@dataclass(frozen=True)
class PushResult:
    delivered: int
    dead: list[str]  # tokens the push service says will never work again
