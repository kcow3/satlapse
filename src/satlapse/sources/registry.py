from __future__ import annotations

import importlib
import threading
from dataclasses import dataclass
from datetime import date

from satlapse.sources.base import NotAvailable, SourceInfo

ALL_BANDS = frozenset({"blue", "green", "red", "nir", "swir16", "swir22"})


@dataclass(frozen=True)
class _Sentinel2(SourceInfo):
    def credit(self, year: int) -> str:
        return f"Contains modified Copernicus Sentinel data {year}"


@dataclass(frozen=True)
class _Landsat(SourceInfo):
    def credit(self, year: int) -> str:
        return "Landsat imagery courtesy of the U.S. Geological Survey"


SENTINEL2 = _Sentinel2(
    key="sentinel-2",
    name="Sentinel-2",
    resolution_m=10,
    first_date=date(2017, 1, 1),
    max_span_years=3,
    revisit="a pass every few days",
    summary="Most detail. 2017 to today, a pass every few days.",
    bands=ALL_BANDS,
    default_mode="dates",
)

LANDSAT = _Landsat(
    key="landsat",
    name="Landsat",
    resolution_m=30,
    first_date=date(1984, 1, 1),
    max_span_years=43,
    revisit="a pass every 8 to 16 days",
    summary="Longest history. 1984 to today, for decades of change.",
    bands=ALL_BANDS,
    default_mode="yearly",
)

SOURCES: dict[str, SourceInfo] = {s.key: s for s in (SENTINEL2, LANDSAT)}


def get_source(key: str) -> SourceInfo:
    try:
        return SOURCES[key]
    except KeyError:
        raise ValueError(f"Unknown imagery source {key!r}. Choose one of: {', '.join(SOURCES)}.") from None


# Sources that can already search and load imagery, as "module:class". Imported on first use,
# so starting the app stays quick.
ENGINES: dict[str, str] = {
    "sentinel-2": "satlapse.sources.sentinel2:Sentinel2",
    "landsat": "satlapse.sources.landsat:Landsat",
}
_engines: dict[str, object] = {}
_engines_lock = threading.Lock()


def get_engine(key: str):
    """The working ImagerySource for a key. Raises NotAvailable for sources that are not ready yet."""
    info = get_source(key)
    if key not in ENGINES:
        raise NotAvailable(f"{info.name} support arrives in a later update. Use Sentinel-2 for now.")
    with _engines_lock:
        if key not in _engines:
            module, cls = ENGINES[key].split(":")
            _engines[key] = getattr(importlib.import_module(module), cls)()
        return _engines[key]
