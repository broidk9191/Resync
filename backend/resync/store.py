"""Temporary in-memory storage of comparison results.

Only the extracted line items are kept (not the PDFs), for a limited time, and
nothing is written to disk. Restarting the server clears everything.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

from .compare import ComparisonResult

TTL_SECONDS = 60 * 60
MAX_ENTRIES = 50


class ComparisonStore:
    def __init__(self, ttl: float = TTL_SECONDS, max_entries: int = MAX_ENTRIES):
        self._ttl = ttl
        self._max = max_entries
        self._data: OrderedDict[str, tuple[float, ComparisonResult]] = OrderedDict()
        self._lock = threading.Lock()

    def _evict(self, now: float) -> None:
        expired = [k for k, (t, _) in self._data.items() if now - t > self._ttl]
        for k in expired:
            del self._data[k]
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def put(self, result: ComparisonResult) -> None:
        with self._lock:
            now = time.monotonic()
            self._data[result.id] = (now, result)
            self._evict(now)

    def get(self, comparison_id: str) -> ComparisonResult | None:
        with self._lock:
            self._evict(time.monotonic())
            entry = self._data.get(comparison_id)
            return entry[1] if entry else None
