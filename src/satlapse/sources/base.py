from __future__ import annotations

from dataclasses import dataclass
from datetime import date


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
