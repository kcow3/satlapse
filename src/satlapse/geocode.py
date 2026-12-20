"""Place search through Nominatim (OpenStreetMap), used by the map's search box.

Follows the Nominatim usage policy: searches only when the user submits (no autocomplete),
at most one request per second, results cached, an identifying User-Agent without
personal details, and attribution shown in the UI. Typed coordinates are answered
locally and never sent anywhere.
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

import httpx

from satlapse import __version__

USER_AGENT = f"satlapse/{__version__} (local satellite timelapse tool; https://github.com/kcow3/satlapse)"
MIN_INTERVAL_S = 1.0
CACHE_SIZE = 256
MAX_QUERY = 200

_COORDS = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


class GeocodeError(Exception):
    """Search failed in a way worth telling the user about."""


class BadCoordinates(GeocodeError):
    """The text is a pair of numbers, but not a point on Earth."""


def parse_coords(q: str) -> tuple[float, float] | None:
    """The point typed, or None if the text is not a pair of numbers. Raises BadCoordinates."""
    m = _COORDS.match(q)
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        return lat, lon
    raise BadCoordinates("Those coordinates are not on the map. Type latitude first (-90 to 90), "
                         "then longitude (-180 to 180), e.g. -25.74, 28.21.")


def _result(d: dict) -> dict:
    parts = [p.strip() for p in d.get("display_name", "").split(",") if p.strip()]
    name = d.get("name") or (parts[0] if parts else "Unnamed place")
    rest = [p for p in parts if p != name and not re.fullmatch(r"\d{3,}(-\d+)?", p)]
    detail_parts = rest[:2] + ([rest[-1]] if len(rest) > 2 else [])
    kind = d.get("type") or ""
    if kind == "yes":
        kind = d.get("category") or ""
    bbox = None
    if bb := d.get("boundingbox"):
        try:
            s, n, w, e = (float(x) for x in bb)
            bbox = [w, s, e, n]
        except (TypeError, ValueError):
            bbox = None
    return {
        "name": name,
        "detail": ", ".join(detail_parts),
        "label": d.get("display_name", name),
        "lat": float(d["lat"]),
        "lon": float(d["lon"]),
        "kind": kind.replace("_", " "),
        "bbox": bbox,
    }


class Geocoder:
    def __init__(
        self,
        url: str,
        client: httpx.Client | None = None,
        *,
        min_interval: float = MIN_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.url = url
        self.client = client or httpx.Client(timeout=10.0)
        self.min_interval = min_interval
        self._clock, self._sleep = clock, sleep
        self._last = -1e9
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str], list[dict]] = OrderedDict()

    def search(self, q: str, lang: str = "en") -> list[dict]:
        """Places called `q`, with their names in `lang` where OpenStreetMap has them."""
        q = " ".join(q.split())[:MAX_QUERY]
        if not q:
            return []
        if coords := parse_coords(q):
            lat, lon = coords
            return [{"name": f"{lat:.5f}, {lon:.5f}", "detail": "Coordinates", "label": q,
                     "lat": lat, "lon": lon, "kind": "coordinates", "bbox": None}]
        key = (q.casefold(), lang)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            wait = self.min_interval - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
            self._last = self._clock()
            try:
                r = self.client.get(
                    self.url,
                    params={"q": q, "format": "jsonv2", "limit": 6, "addressdetails": 0},
                    headers={"User-Agent": USER_AGENT, "Accept-Language": lang if lang == "en" else f"{lang},en;q=0.5"},
                )
                r.raise_for_status()
                results = [_result(d) for d in r.json()]
            except httpx.HTTPStatusError as e:
                raise GeocodeError(f"Place search answered with an error ({e.response.status_code}). Try again shortly.") from e
            except (httpx.HTTPError, ValueError, KeyError) as e:
                raise GeocodeError("Place search is not reachable right now. You can type coordinates, e.g. -25.74, 28.21.") from e
            self._cache[key] = results
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return results
