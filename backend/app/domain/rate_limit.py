"""Fixed-window request limit per key, in memory (there is one API process)."""

from collections.abc import Callable
from datetime import datetime
from math import ceil

from app.domain.errors import RateLimited


class RateLimiter:
    def __init__(self, limit: int, clock: Callable[[], datetime], window_seconds: int = 60) -> None:
        self._limit = limit
        self._clock = clock
        self._window = window_seconds
        self._current = -1
        self._counts: dict[str, int] = {}

    def hit(self, key: str) -> None:
        now = self._clock().timestamp()
        window = int(now // self._window)
        if window != self._current:
            self._current, self._counts = window, {}  # old windows are dropped, so no growth
        self._counts[key] = self._counts.get(key, 0) + 1
        if self._counts[key] > self._limit:
            raise RateLimited(retry_after=max(1, ceil((window + 1) * self._window - now)))
