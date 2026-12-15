"""Tiny in-memory sliding-window counters (one Railway replica, so memory is enough)."""
from __future__ import annotations

import threading
import time


class SlidingCounter:
    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit, self.window = limit, window_seconds
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        hits = [t for t in self._hits.get(key, []) if now - t < self.window]
        if hits:
            self._hits[key] = hits
        else:
            self._hits.pop(key, None)
        return hits

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.time())) >= self.limit

    def hit(self, key: str) -> None:
        with self._lock:
            now = time.time()
            self._hits[key] = self._recent(key, now) + [now]

    def allow(self, key: str) -> bool:
        """Count this attempt and say whether it is within the limit."""
        with self._lock:
            now = time.time()
            hits = self._recent(key, now)
            if len(hits) >= self.limit:
                return False
            self._hits[key] = hits + [now]
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def retry_after(self, key: str) -> int:
        with self._lock:
            hits = self._recent(key, time.time())
            return int(self.window - (time.time() - hits[0])) + 1 if hits else 0
