"""A fake imagery source: synthetic scenes, no network."""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime

import numpy as np

from satlapse.sources.base import BANDS, CLOUD_HIGH, NO_DATA, VEGETATION, Pass, Scene
from satlapse.sources.registry import SENTINEL2

AREA = {"lat": -25.74, "lon": 28.2119, "width_km": 3, "aspect": "16:9"}


def make_pass(day: str, platform: str = "Sentinel-2A", cloud: float = 1.0, kind: str = "clear") -> Pass:
    d = date.fromisoformat(day)
    return Pass(id=f"{d:%Y%m%d}-S2{platform[-1]}", source="sentinel-2",
                acquired=datetime(d.year, d.month, d.day, 7, 50, tzinfo=UTC), platform=platform,
                scene_cloud=cloud, items=(kind,))


def make_scene(p: Pass, shape: tuple[int, int], kind: str = "clear") -> Scene:
    h, w = shape
    quality = np.full(shape, VEGETATION, np.uint8)
    if kind == "cloudy":
        quality[: h // 2] = CLOUD_HIGH
    elif kind == "cloudy-bottom":
        quality[h // 2:] = CLOUD_HIGH
    elif kind == "speck":  # one small solid cloud, under the 5% total
        quality[h // 2: h // 2 + 20, w // 2: w // 2 + 20] = CLOUD_HIGH
    elif kind == "edge":  # the satellite saw only part of the box
        quality[:, : w // 3] = NO_DATA
    bands = {b: np.full(shape, 900 + 100 * i, np.uint16) for i, b in enumerate(BANDS)}
    for b in BANDS:
        bands[b][quality == NO_DATA] = 0
    return Scene(pass_id=p.id, acquired=p.acquired, platform=p.platform, scene_cloud=p.scene_cloud,
                 bands=bands, quality=quality)


class FakeSource:
    """Passes carry their kind in items[0]: clear, cloudy, cloudy-bottom, speck, edge, flaky (fails once), broken (always fails)."""

    info = SENTINEL2

    def __init__(self, passes: list[Pass]):
        self.passes = passes
        self.searches = 0
        self.loads: list[str] = []
        self._failed_once: set[str] = set()
        self._lock = threading.Lock()

    def search(self, area, start, end):
        self.searches += 1
        return [p for p in self.passes if start <= p.date <= end]

    def load(self, p, grid):
        kind = p.items[0]
        with self._lock:
            self.loads.append(p.id)
            if kind == "broken" or (kind == "flaky" and p.id not in self._failed_once):
                self._failed_once.add(p.id)
                raise ConnectionError("connection reset")
        return make_scene(p, grid.shape, kind if kind in ("cloudy", "cloudy-bottom", "speck", "edge") else "clear")

    def pass_megabytes(self, grid):
        return 2.0


def engines_for(source: FakeSource):
    from satlapse.sources import get_engine

    def engines(key: str):
        return source if key == "sentinel-2" else get_engine(key)

    return engines


def make_run(root, passes=None, **config):
    """A finished run made by the real pipeline from fake scenes. Returns (store, run data)."""
    from satlapse.cache import SceneCache
    from satlapse.catalog import Catalog
    from satlapse.models import RunConfig
    from satlapse.pipeline import Pipeline
    from satlapse.runs import RunStore

    passes = passes or [make_pass("2026-01-05"), make_pass("2026-01-10", kind="cloudy"), make_pass("2026-01-20")]
    store = RunStore(root / "runs")
    pipeline = Pipeline(Catalog(engines=engines_for(FakeSource(passes))), SceneCache(root / "cache"), store,
                        sleep=lambda s: None)
    base = {"name": "Union Buildings", "area": AREA, "start": date(2026, 1, 1), "end": date(2026, 1, 31)}
    return store, pipeline.run(RunConfig(**{**base, **config}))
