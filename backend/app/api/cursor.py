"""The opaque list cursor."""

import base64
from datetime import datetime
from uuid import UUID

from app.domain.cases import Position
from app.domain.errors import BadCursor


def encode(position: Position) -> str:
    raw = f"{position.created_at.isoformat()}|{position.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode(cursor: str) -> Position:
    try:
        created_at, case_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        position = Position(datetime.fromisoformat(created_at), UUID(case_id))
    except ValueError as exc:
        raise BadCursor from exc
    if position.created_at.tzinfo is None:
        raise BadCursor
    return position
