"""Settings for a timelapse, shared by the web API, the command line and the pipeline."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from satlapse.area import Area
from satlapse.sources import SOURCES, get_source
from satlapse.views import VIEWS

Mode = Literal["dates", "monthly", "yearly"]
Strictness = Literal["relaxed", "balanced", "strict"]


class RunConfig(BaseModel):
    name: str = Field(default="", max_length=120)
    area: Area
    source: str = "sentinel-2"
    start: date
    end: date
    months: list[int] = Field(default_factory=list)  # empty = all year
    mode: Mode = "dates"
    view: str = "natural"
    strict: Strictness = "balanced"
    steady: bool = True  # even out brightness and colour between frames (see light.py)

    @field_validator("name")
    @classmethod
    def _tidy_name(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("source")
    @classmethod
    def _known_source(cls, v: str) -> str:
        if v not in SOURCES:
            raise ValueError(f"Unknown imagery source {v!r}. Choose one of: {', '.join(SOURCES)}.")
        return v

    @field_validator("view")
    @classmethod
    def _known_view(cls, v: str) -> str:
        if v not in VIEWS:
            raise ValueError(f"Unknown view {v!r}. Choose one of: {', '.join(VIEWS)}.")
        return v

    @field_validator("months")
    @classmethod
    def _months(cls, v: list[int]) -> list[int]:
        if any(m < 1 or m > 12 for m in v):
            raise ValueError("Months are numbered 1 (January) to 12 (December).")
        v = sorted(set(v))
        return [] if len(v) == 12 else v

    @model_validator(mode="after")
    def _dates(self) -> RunConfig:
        src = get_source(self.source)
        other = " or switch to Landsat" if self.source == "sentinel-2" else ""
        if self.start > self.end:
            raise ValueError("The start date is after the end date.")
        if self.start < src.first_date:
            raise ValueError(f"{src.name} data starts in {src.first_date.year}. Pick a later start"
                             f"{', or switch to Landsat for older imagery' if other else ''}.")
        if self.end > date.today():
            raise ValueError("The end date is in the future.")
        if (self.end - self.start).days > src.max_span_years * 366:
            raise ValueError(f"{src.name} runs are limited to {src.max_span_years} years. Shorten the time span{other}.")
        return self

    @property
    def title(self) -> str:
        return self.name or f"Area at {self.area.lat:.4f}, {self.area.lon:.4f}"

    def in_season(self, d: date) -> bool:
        return not self.months or d.month in self.months


class ExportConfig(BaseModel):
    """How to turn a run's frames into a video or animation."""

    format: Literal["mp4", "webp", "gif", "zip"] = "mp4"
    size: Literal["1080", "720", "orig"] = "1080"
    fps: int = Field(default=4, ge=1, le=12)
    crossfade: bool = True
    hold: bool = True  # pause on the last frame
    title_card: bool = False
    title: str = Field(default="", max_length=80)
    subtitle: str = Field(default="", max_length=120)
    encoder: Literal["browser", "ffmpeg"] = "browser"  # MP4 only

    @field_validator("title", "subtitle")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return " ".join(v.split())


DEFAULT_PLACE = {
    "name": "Union Buildings, Pretoria",
    "area": {"lat": -25.74, "lon": 28.2119, "width_km": 3.0, "aspect": "16:9"},
    "source": "sentinel-2",
    "mode": "dates",
    "view": "natural",
}


def readable_errors(errors: list[dict]) -> str:
    """Pydantic errors as one plain sentence list, for people rather than programs."""
    msgs = []
    for err in errors:
        msg = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
        loc = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query"))
        msgs.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(msgs) or "Invalid settings."
