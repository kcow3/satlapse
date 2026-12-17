"""The area of a timelapse: a box shaped like the video, centred on a point.

The box is `width_km` wide; its height follows from the aspect ratio
(16:9, 1:1 or 9:16), so what you frame on the map is exactly what the video shows.
"""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Aspect = Literal["16:9", "1:1", "9:16"]
ASPECTS: dict[str, float] = {"16:9": 16 / 9, "1:1": 1.0, "9:16": 9 / 16}

KM_PER_DEG_LAT = 111.32
MAX_SIDE_KM = 25.0  # safety limit on download size, not a data limit
MIN_SIDE_KM = 0.4
MIN_LAT, MAX_LAT = -80.0, 84.0  # the UTM range


class Area(BaseModel):
    lat: float = Field(ge=MIN_LAT, le=MAX_LAT)
    lon: float = Field(ge=-180, le=180)
    width_km: float = Field(gt=0)
    aspect: Aspect = "16:9"

    @model_validator(mode="after")
    def _check_size(self) -> Area:
        long_side = max(self.width_km, self.height_km)
        short_side = min(self.width_km, self.height_km)
        if long_side > MAX_SIDE_KM + 1e-9:
            raise ValueError(f"The box is {long_side:.1f} km on its long side; the limit is {MAX_SIDE_KM:g} km.")
        if short_side < MIN_SIDE_KM - 1e-9:
            raise ValueError(f"The box is {short_side:.2f} km on its short side; the minimum is {MIN_SIDE_KM:g} km.")
        return self

    @property
    def ratio(self) -> float:
        return ASPECTS[self.aspect]

    @property
    def height_km(self) -> float:
        return self.width_km / self.ratio

    def bbox(self) -> tuple[float, float, float, float]:
        """(west, south, east, north) in degrees."""
        d_lat = self.height_km / 2 / KM_PER_DEG_LAT
        d_lon = self.width_km / 2 / (KM_PER_DEG_LAT * math.cos(math.radians(self.lat)))
        return (self.lon - d_lon, self.lat - d_lat, self.lon + d_lon, self.lat + d_lat)

    def utm_zone(self) -> int:
        return min(60, max(1, math.floor((self.lon + 180) / 6) + 1))

    def utm_epsg(self) -> int:
        return (32600 if self.lat >= 0 else 32700) + self.utm_zone()

    def pixels(self, resolution_m: float) -> tuple[int, int]:
        """Image size (width, height) at a given pixel size in metres."""
        return (round(self.width_km * 1000 / resolution_m), round(self.height_km * 1000 / resolution_m))
