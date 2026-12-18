"""Finding passes, with a short-lived cache so the preview and the run share one search."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import date

from satlapse.area import Area
from satlapse.sources import ImagerySource, Pass, get_engine

TTL = 3600.0  # seconds a search result is reused
MAX_ENTRIES = 64


class Catalog:
    def __init__(self, engines: Callable[[str], ImagerySource] = get_engine, ttl: float = TTL,
                 clock: Callable[[], float] = time.monotonic):
        self._engines = engines
        self._ttl = ttl
        self._clock = clock
        self._results: dict[tuple, tuple[float, list[Pass]]] = {}
        self._locks: dict[tuple, threading.Lock] = {}
        self._lock = threading.Lock()

    def engine(self, source: str) -> ImagerySource:
        """The source's engine. Raises NotAvailable for sources that are not ready yet."""
        return self._engines(source)

    def passes(self, source: str, area: Area, start: date, end: date, months: list[int] | None = None) -> list[Pass]:
        """Passes over the box, oldest first, in the chosen months. The season is applied after the
        search, so changing it never searches again."""
        engine = self.engine(source)
        key = (source, tuple(round(v, 5) for v in area.bbox()), start, end)
        with self._lock:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:  # two previews of the same box search once
            hit = self._results.get(key)
            if hit is None or self._clock() - hit[0] > self._ttl:
                found = engine.search(area, start, end)
                with self._lock:
                    if len(self._results) >= MAX_ENTRIES:
                        oldest = min(self._results, key=lambda k: self._results[k][0])
                        self._results.pop(oldest)
                        self._locks.pop(oldest, None)
                    self._results[key] = (self._clock(), found)
                hit = self._results[key]
        return [p for p in hit[1] if not months or p.date.month in months]
