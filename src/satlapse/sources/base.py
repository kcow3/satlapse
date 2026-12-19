"""What every imagery source has in common.

After loading, every source uses one convention, so nothing downstream needs to know
where a scene came from:

- bands are surface reflectance x 10 000 as uint16, with 0 meaning "no data"
  (offsets and scales are applied when loading);
- a quality map uses Sentinel-2 scene-classification (SCL) classes, below.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import numpy as np

    from satlapse.area import Area, Grid

# Quality classes (Sentinel-2 SCL numbering)
NO_DATA = 0
SATURATED = 1
DARK = 2
SHADOW = 3
VEGETATION = 4
BARE = 5
WATER = 6
UNCLASSIFIED = 7
CLOUD_MEDIUM = 8
CLOUD_HIGH = 9
CIRRUS = 10
SNOW = 11

BANDS = ("blue", "green", "red", "nir", "swir16", "swir22")


class SearchError(RuntimeError):
    """The imagery catalogue could not be searched. The message is shown to the user."""


class NotAvailable(ValueError):
    """The source exists but cannot be used yet. The message is shown to the user."""


@dataclass(frozen=True)
class Pass:
    """One satellite passing over the box on one day. May span several catalogue items (tiles)."""

    id: str  # unique within the source and stable across searches, e.g. "20261113-S2A"
    source: str
    acquired: datetime  # UTC
    platform: str  # e.g. "Sentinel-2A"
    scene_cloud: float  # cloud cover of the whole scene(s), percent, from the catalogue
    items: tuple[Any, ...] = field(default=(), compare=False, repr=False)  # what the source needs to load it
    gaps: bool = False  # the sensor leaves holes in every image (Landsat 7 since 2003)

    @property
    def date(self) -> date:
        return self.acquired.date()


@dataclass
class Scene:
    """A pass loaded onto a grid, in the common convention."""

    pass_id: str
    acquired: datetime
    platform: str
    scene_cloud: float
    bands: dict[str, np.ndarray]  # name -> uint16 (rows, cols)
    quality: np.ndarray  # uint8 (rows, cols), SCL classes


class ImagerySource(Protocol):
    """A provider of imagery. New sources (for example a sharper commercial one) implement this."""

    info: SourceInfo

    def search(self, area: Area, start: date, end: date) -> list[Pass]:
        """All passes over the box between start and end (inclusive). Raises SearchError."""
        ...

    def load(self, p: Pass, grid: Grid) -> Scene:
        """Read one pass onto the grid. Raises on network errors; the caller retries."""
        ...

    def pass_megabytes(self, grid: Grid) -> float:
        """Rough download size of one pass for this grid, for the preview."""
        ...


SourceFactory = Callable[[], ImagerySource]


@dataclass(frozen=True)
class SourceInfo:
    """What the UI and validation need to know about an imagery source."""

    key: str
    name: str
    resolution_m: float
    first_date: date
    max_span_years: int
    revisit: str  # plain-language revisit, for the UI
    summary: str  # one line for the satellite picker
    bands: frozenset[str]
    default_mode: str
    needs_key: str | None = None  # env var holding an API key; None = free and anonymous

    def credit(self, year: int) -> str:
        raise NotImplementedError

    def to_json(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "resolution_m": self.resolution_m,
            "first_date": self.first_date.isoformat(),
            "max_span_years": self.max_span_years,
            "revisit": self.revisit,
            "summary": self.summary,
            "bands": sorted(self.bands),
            "default_mode": self.default_mode,
        }
