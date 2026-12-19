"""Landsat 4 to 9 Collection 2 Level-2 (surface reflectance), from Microsoft Planetary Computer.

Landsat images are 30 m pixels, from 1982 to today. Values are scaled to the common convention
(reflectance x 10 000, 0 = no data) at load, and the QA_PIXEL bit flags become the same quality
classes Sentinel-2 uses. Planetary Computer is the only catalogue: other copies of Landsat on the
web are in "requester pays" storage, which needs a paid cloud account.

Landsat 7's scan-line corrector failed on 31 May 2003. Its later images miss about a fifth of every
scene in stripes; those pixels load as no data, so single frames are left out for gaps and blends
fill the stripes from other passes.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, date
from statistics import mean

import numpy as np

from satlapse.area import Area, Grid
from satlapse.sources.base import (
    BANDS,
    CIRRUS,
    CLOUD_HIGH,
    CLOUD_MEDIUM,
    NO_DATA,
    SHADOW,
    SNOW,
    VEGETATION,
    WATER,
    Pass,
    Scene,
    SearchError,
)
from satlapse.sources.registry import LANDSAT
from satlapse.sources.sentinel2 import _open_client, _setup, fuse

log = logging.getLogger(__name__)

PC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "landsat-c2-l2"
ASSETS = {"blue": "blue", "green": "green", "red": "red", "nir": "nir08", "swir16": "swir16", "swir22": "swir22",
          "quality": "qa_pixel"}
# A Landsat scene is 185 km wide, so a cloudy scene can still have a clear box. The box's own
# cloud check decides; this only skips scenes that are almost certainly overcast.
MAX_SCENE_CLOUD = 70
SCALE, OFFSET = 0.0000275, -0.2  # surface reflectance = value * SCALE + OFFSET
SLC_OFF = date(2003, 5, 31)
BLOCK = 256  # Landsat COGs are stored in 256-pixel blocks

# QA_PIXEL bits
FILL, DILATED, CIRRUS_BIT, CLOUD_BIT, SHADOW_BIT, SNOW_BIT, WATER_BIT = 0, 1, 2, 3, 4, 5, 7


def platform_name(platform: str | None) -> tuple[str, str]:
    """("Landsat 8", "L8") from "landsat-8"."""
    p = (platform or "").strip().lower()
    digit = p.rsplit("-", 1)[-1] if "-" in p else p[-1:]
    if digit.isdigit():
        return f"Landsat {digit}", f"L{digit}"
    return "Landsat", "L"


def striped(p: Pass) -> bool:
    """Landsat 7 after its scan-line corrector failed: about a fifth of each image is missing."""
    return p.platform == "Landsat 7" and p.date >= SLC_OFF


def group_passes(items: list) -> list[Pass]:
    """One Pass per satellite per day; neighbouring scenes of the same orbit are fused."""
    groups: dict[tuple[date, str], list] = {}
    for item in items:
        _, short = platform_name(item.properties.get("platform"))
        groups.setdefault((item.datetime.astimezone(UTC).date(), short), []).append(item)
    passes = []
    for (day, short), group in sorted(groups.items()):
        group.sort(key=lambda i: i.properties.get("eo:cloud_cover", 100.0))
        clouds = [float(i.properties["eo:cloud_cover"]) for i in group if i.properties.get("eo:cloud_cover") is not None]
        p = Pass(
            id=f"{day:%Y%m%d}-{short}",
            source=LANDSAT.key,
            acquired=min(i.datetime.astimezone(UTC) for i in group),
            platform=platform_name(group[0].properties.get("platform"))[0],
            scene_cloud=round(mean(clouds), 2) if clouds else 0.0,
            items=tuple(("pc", i) for i in group),
        )
        passes.append(replace(p, gaps=striped(p)))
    return passes


def quality_from_qa(qa: np.ndarray) -> np.ndarray:
    """QA_PIXEL flags -> the common quality classes. Later rules win where flags overlap."""
    bit = lambda n: (qa >> n) & 1 == 1  # noqa: E731
    q = np.full(qa.shape, VEGETATION, np.uint8)  # clear land; Landsat does not say what kind
    q[bit(WATER_BIT)] = WATER
    q[bit(SNOW_BIT)] = SNOW
    q[bit(SHADOW_BIT)] = SHADOW
    q[bit(CIRRUS_BIT) | bit(DILATED)] = CIRRUS  # thin cloud and cloud edges: bad, but not solid cloud
    confident = ((qa >> 8) & 3) == 3
    q[bit(CLOUD_BIT)] = CLOUD_MEDIUM
    q[bit(CLOUD_BIT) & confident] = CLOUD_HIGH
    q[bit(FILL)] = NO_DATA
    return q


def to_common(raw: dict[str, np.ndarray], qa: np.ndarray) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Raw Landsat values -> reflectance x 10 000 (uint16, 0 = no data) and the quality map."""
    valid = (qa & 1) == 0
    for b in BANDS:
        valid &= raw[b] != 0  # Landsat 7 stripes and scene edges
    bands = {}
    for b in BANDS:
        v = np.round(raw[b].astype(np.float32) * (SCALE * 10000) + OFFSET * 10000)
        v = np.clip(v, 1, 65535).astype(np.uint16)
        v[~valid] = 0
        bands[b] = v
    quality = np.where(valid, quality_from_qa(qa), NO_DATA).astype(np.uint8)
    return bands, quality


class Landsat:
    info = LANDSAT
    seconds_per_pass = 7.2  # on one download worker (measured: 256 passes of a 10 km box in 461 s on 4)

    def __init__(self, open_client=None, max_scene_cloud: float = MAX_SCENE_CLOUD):
        self._open = open_client or _open_client
        self.max_scene_cloud = max_scene_cloud

    def search(self, area: Area, start: date, end: date) -> list[Pass]:
        try:
            client = self._open(PC_URL)
            found = client.search(
                collections=[COLLECTION],
                bbox=list(area.bbox()),
                datetime=f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
                query={"eo:cloud_cover": {"lt": self.max_scene_cloud}},
                limit=500,
            )
            return group_passes(list(found.items()))
        except Exception as e:  # noqa: BLE001 - shown to the user as one readable message
            log.warning("Landsat search failed: %s", e)
            raise SearchError("Could not search for Landsat imagery on Planetary Computer. "
                              "Check your internet connection and try again.") from None

    def load(self, p: Pass, grid: Grid) -> Scene:
        _setup()
        import odc.stac
        import planetary_computer
        from affine import Affine
        from odc.geo.geobox import GeoBox

        geobox = GeoBox(grid.shape, Affine(grid.resolution, 0, grid.west, 0, -grid.resolution, grid.north),
                        f"EPSG:{grid.epsg}")
        result = None
        for _, item in p.items:
            item = planetary_computer.sign(item)  # a fresh signature per read; tokens expire
            ds = odc.stac.load(
                [item],
                bands=list(ASSETS.values()),
                geobox=geobox,
                dtype="uint16",
                resampling={"*": "bilinear", "qa_pixel": "nearest"},
                pool=len(ASSETS),
            )
            raw = {b: ds[ASSETS[b]].values[0] for b in BANDS}
            result = fuse(result, to_common(raw, ds["qa_pixel"].values[0]))
        if result is None:
            raise ValueError(f"Pass {p.id} has no images to load.")
        bands, quality = result
        return Scene(pass_id=p.id, acquired=p.acquired, platform=p.platform, scene_cloud=p.scene_cloud,
                     bands=bands, quality=quality)

    def gap_reason(self, p: Pass) -> str | None:
        """Why a pass with gaps has them, when it is not just the edge of the scene."""
        if striped(p):
            return "Missing stripes: Landsat 7's scan-line fault (since 2003)"
        return None

    def pass_megabytes(self, grid: Grid) -> float:
        """Every 256-pixel block the box touches is read whole."""
        span = BLOCK * 30
        blocks = (grid.width * grid.resolution / span + 1) * (grid.height * grid.resolution / span + 1)
        return len(ASSETS) * blocks * BLOCK * BLOCK * 2 * 0.5 / 1e6
