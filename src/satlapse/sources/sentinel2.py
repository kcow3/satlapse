"""Sentinel-2 Level-2A surface reflectance.

Searched and read from Microsoft Planetary Computer (anonymous, URLs signed per read).
If that search fails, Element84 Earth Search is used instead. Only the box is read from
each image (cloud-optimised GeoTIFFs), never whole tiles.
"""

from __future__ import annotations

import logging
import threading
import warnings
from datetime import UTC, date
from statistics import mean

import numpy as np

from satlapse.area import Area, Grid
from satlapse.sources.base import BANDS, Pass, Scene, SearchError
from satlapse.sources.registry import SENTINEL2

log = logging.getLogger(__name__)

PROVIDERS = (
    ("pc", "https://planetarycomputer.microsoft.com/api/stac/v1"),
    ("es", "https://earth-search.aws.element84.com/v1"),
)
COLLECTION = "sentinel-2-l2a"
ASSETS = {
    "pc": {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir16": "B11", "swir22": "B12", "quality": "SCL"},
    "es": {"blue": "blue", "green": "green", "red": "red", "nir": "nir", "swir16": "swir16", "swir22": "swir22",
           "quality": "scl"},
}
TWENTY_METRE = ("swir16", "swir22", "quality")  # stored at 20 m; the rest at 10 m
BASELINE_04_FROM = date(2022, 1, 25)  # processing baseline 04.00 added +1000 to every value
MAX_SCENE_CLOUD = 40  # percent; cloudier scenes almost never give a clear box
SEARCH_TIMEOUT = 30  # seconds

_setup_lock = threading.Lock()
_set_up = False


def _setup() -> None:
    """One-time reader setup. Warning filters are global on purpose: catch_warnings is not thread-safe."""
    global _set_up
    with _setup_lock:
        if _set_up:
            return
        import odc.stac
        from rasterio.errors import NotGeoreferencedWarning

        warnings.filterwarnings("ignore", category=NotGeoreferencedWarning)
        warnings.filterwarnings("ignore", message="invalid value encountered in cast")
        odc.stac.configure_rio(cloud_defaults=True)
        _set_up = True


def boa_offset(properties: dict, acquired: date) -> int:
    """The value added to every reflectance by the processing baseline (0 or 1000)."""
    if properties.get("earthsearch:boa_offset_applied"):
        return 0
    baseline = properties.get("s2:processing_baseline")
    if baseline:
        try:
            return 1000 if float(baseline) >= 4.0 else 0
        except ValueError:
            pass
    log.warning("No processing baseline for a scene on %s; guessing from the date.", acquired)
    return 1000 if acquired >= BASELINE_04_FROM else 0


def platform_name(platform: str | None) -> tuple[str, str]:
    """("Sentinel-2A", "S2A") from catalogue spellings like "Sentinel-2A" or "sentinel-2a"."""
    p = (platform or "sentinel-2").strip().lower()
    if p.startswith("sentinel-2") and len(p) == len("sentinel-2a"):
        unit = p[-1].upper()
        return f"Sentinel-2{unit}", f"S2{unit}"
    return "Sentinel-2", "S2"


def group_passes(items: list, provider: str) -> list[Pass]:
    """One Pass per satellite per day. A box on a tile edge gets every tile of that pass."""
    groups: dict[tuple[date, str], list] = {}
    for item in items:
        acquired = item.datetime.astimezone(UTC)
        _, short = platform_name(item.properties.get("platform"))
        groups.setdefault((acquired.date(), short), []).append(item)
    passes = []
    for (day, short), group in sorted(groups.items()):
        group.sort(key=lambda i: i.properties.get("eo:cloud_cover", 100.0))  # clearest tile wins when fusing
        clouds = [float(i.properties["eo:cloud_cover"]) for i in group if i.properties.get("eo:cloud_cover") is not None]
        passes.append(Pass(
            id=f"{day:%Y%m%d}-{short}",
            source=SENTINEL2.key,
            acquired=min(i.datetime.astimezone(UTC) for i in group),
            platform=platform_name(group[0].properties.get("platform"))[0],
            scene_cloud=round(mean(clouds), 2) if clouds else 0.0,
            items=tuple((provider, i) for i in group),
        ))
    return passes


def to_common(raw: dict[str, np.ndarray], scl: np.ndarray, offset: int) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Raw Sentinel-2 values -> reflectance x 10 000 (uint16, 0 = no data) and the quality map."""
    valid = scl != 0
    for b in BANDS:
        valid &= raw[b] != 0
    bands = {}
    for b in BANDS:
        v = np.clip(raw[b].astype(np.int32) - offset, 1, 65535)
        v[~valid] = 0
        bands[b] = v.astype(np.uint16)
    quality = np.where(valid, scl, 0).astype(np.uint8)
    return bands, quality


def fuse(into: tuple[dict, np.ndarray] | None, add: tuple[dict, np.ndarray]) -> tuple[dict, np.ndarray]:
    """Fill the gaps of one tile with another tile of the same pass."""
    if into is None:
        return add
    bands, quality = into
    fill = (quality == 0) & (add[1] != 0)
    if fill.any():
        for b in BANDS:
            bands[b][fill] = add[0][b][fill]
        quality[fill] = add[1][fill]
    return bands, quality


class Sentinel2:
    info = SENTINEL2
    seconds_per_pass = 3.5  # on one download worker (measured: 60 passes of a 3 km box in 52 s on 4)

    def __init__(self, open_client=None, max_scene_cloud: float = MAX_SCENE_CLOUD):
        self._open = open_client or _open_client
        self.max_scene_cloud = max_scene_cloud

    def search(self, area: Area, start: date, end: date) -> list[Pass]:
        for provider, url in PROVIDERS:
            try:
                client = self._open(url)
                found = client.search(
                    collections=[COLLECTION],
                    bbox=list(area.bbox()),
                    datetime=f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
                    query={"eo:cloud_cover": {"lt": self.max_scene_cloud}},
                    limit=250,
                )
                return group_passes(list(found.items()), provider)
            except Exception as e:  # noqa: BLE001 - any failure means: try the next catalogue
                log.warning("Sentinel-2 search on %s failed: %s", url, e)
        raise SearchError("Could not search for Sentinel-2 imagery: Planetary Computer and Earth Search "
                          "both failed. Check your internet connection and try again.")

    def load(self, p: Pass, grid: Grid) -> Scene:
        _setup()
        import odc.stac
        import planetary_computer
        from affine import Affine
        from odc.geo.geobox import GeoBox

        geobox = GeoBox(grid.shape, Affine(grid.resolution, 0, grid.west, 0, -grid.resolution, grid.north),
                        f"EPSG:{grid.epsg}")
        result = None
        for provider, item in p.items:
            if provider == "pc":
                item = planetary_computer.sign(item)  # a fresh signature per read; tokens expire
            names = ASSETS[provider]
            ds = odc.stac.load(
                [item],
                bands=list(names.values()),
                geobox=geobox,
                dtype="uint16",  # gaps stay 0 instead of becoming NaN
                resampling={"*": "nearest", names["swir16"]: "bilinear", names["swir22"]: "bilinear"},
                pool=len(names),
            )
            raw = {b: ds[names[b]].values[0] for b in BANDS}
            scl = ds[names["quality"]].values[0]
            result = fuse(result, to_common(raw, scl, boa_offset(item.properties, p.date)))
        if result is None:
            raise ValueError(f"Pass {p.id} has no images to load.")
        bands, quality = result
        return Scene(pass_id=p.id, acquired=p.acquired, platform=p.platform, scene_cloud=p.scene_cloud,
                     bands=bands, quality=quality)

    def pass_megabytes(self, grid: Grid) -> float:
        """Images are stored in 512-pixel blocks and every touched block is read whole."""
        block = 512
        total = 0.0
        for band in (*BANDS, "quality"):
            res = 20 if band in TWENTY_METRE else 10
            span = block * res  # metres covered by one block
            blocks = (grid.width * grid.resolution / span + 1) * (grid.height * grid.resolution / span + 1)
            total += blocks * block * block * 2 * 0.5  # uint16, about half after compression
        return total / 1e6


def _open_client(url: str):
    import pystac_client

    return pystac_client.Client.open(url, timeout=SEARCH_TIMEOUT)
