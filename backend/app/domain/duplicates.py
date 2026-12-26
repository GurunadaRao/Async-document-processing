"""When a new report is the same problem as an open case. No I/O."""

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from uuid import UUID

from app.domain.cases import NewReport, Priority

# Cosine similarity of the two reports' embeddings, set with `evaluation/duplicates.py`.
# A wrong merge is worse than a missed one, so it leans high.
SIMILARITY = 0.91
RADIUS_M = 250
BOOST_REPORTERS = 5
_NEXT = {
    Priority.LOW: Priority.MEDIUM,
    Priority.MEDIUM: Priority.HIGH,
    Priority.HIGH: Priority.CRITICAL,
}


@dataclass(frozen=True)
class Candidate:
    """An unresolved case, seen through its first report."""

    case_id: UUID
    ward: str
    latitude: float | None
    longitude: float | None
    vector: list[float]


def similarity(first: list[float], second: list[float]) -> float:
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    size = sqrt(sum(a * a for a in first)) * sqrt(sum(b * b for b in second))
    return dot / size if size else 0.0


def metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    half = (
        sin(radians(lat2 - lat1) / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_000 * asin(sqrt(half))


def is_near(report: NewReport, other: Candidate) -> bool:
    """Within 250 m, or in the same ward if either has no coordinates."""
    if (
        report.latitude is None
        or report.longitude is None
        or other.latitude is None
        or other.longitude is None
    ):
        return report.ward.casefold() == other.ward.casefold()
    return metres(report.latitude, report.longitude, other.latitude, other.longitude) <= RADIUS_M


def closest(report: NewReport, vector: list[float], candidates: list[Candidate]) -> UUID | None:
    """The case to join, or None."""
    scored = [(similarity(vector, c.vector), c.case_id) for c in candidates if is_near(report, c)]
    best = max(scored, default=None, key=lambda pair: pair[0])
    return best[1] if best and best[0] >= SIMILARITY else None


def boosted(priority: Priority) -> Priority | None:
    """One level up; None if there is none."""
    return _NEXT.get(priority)
