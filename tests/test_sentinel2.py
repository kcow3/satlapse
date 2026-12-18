from datetime import UTC, date, datetime
from types import SimpleNamespace

import numpy as np
import pytest

from satlapse.area import Area
from satlapse.sources.base import SearchError
from satlapse.sources.sentinel2 import Sentinel2, boa_offset, fuse, group_passes, platform_name, to_common

AREA = Area(lat=-25.74, lon=28.2119, width_km=3)


def item(day="2026-11-13", hour=7, platform="Sentinel-2A", cloud=0.5, **props):
    d = date.fromisoformat(day)
    return SimpleNamespace(datetime=datetime(d.year, d.month, d.day, hour, 51, tzinfo=UTC),
                           properties={"platform": platform, "eo:cloud_cover": cloud, **props}, id=f"{day}-{platform}")


@pytest.mark.parametrize(("props", "day", "offset"), [
    ({"s2:processing_baseline": "05.13"}, date(2026, 1, 1), 1000),
    ({"s2:processing_baseline": "03.01"}, date(2021, 6, 1), 0),
    ({"earthsearch:boa_offset_applied": True, "s2:processing_baseline": "05.13"}, date(2026, 1, 1), 0),
    ({}, date(2022, 1, 25), 1000),  # no baseline: guessed from the date
    ({}, date(2021, 12, 1), 0),
])
def test_boa_offset(props, day, offset):
    assert boa_offset(props, day) == offset


def test_platform_names():
    assert platform_name("Sentinel-2A") == ("Sentinel-2A", "S2A")
    assert platform_name("sentinel-2c") == ("Sentinel-2C", "S2C")
    assert platform_name(None) == ("Sentinel-2", "S2")


def test_one_pass_per_satellite_per_day():
    items = [item(cloud=3.0), item(cloud=1.0, **{"s2:mgrs_tile": "35JPN"}),  # two tiles, same pass
             item(platform="Sentinel-2B"), item(day="2026-11-11", platform="Sentinel-2C")]
    passes = group_passes(items, "pc")
    assert [p.id for p in passes] == ["20261111-S2C", "20261113-S2A", "20261113-S2B"]
    two_tiles = passes[1]
    assert len(two_tiles.items) == 2
    assert two_tiles.items[0][1].properties["eo:cloud_cover"] == 1.0  # clearest tile first
    assert two_tiles.scene_cloud == 2.0
    assert two_tiles.platform == "Sentinel-2A"
    assert all(provider == "pc" for provider, _ in two_tiles.items)


def test_to_common_applies_offset_and_marks_gaps():
    raw = {b: np.array([[1500, 1000, 0, 3000]], np.uint16) for b in ("blue", "green", "red", "nir", "swir16", "swir22")}
    scl = np.array([[4, 4, 4, 0]], np.uint8)
    bands, quality = to_common(raw, scl, 1000)
    assert bands["red"].tolist() == [[500, 1, 0, 0]]  # offset removed, dark clipped to 1, gaps 0
    assert quality.tolist() == [[4, 4, 0, 0]]
    assert bands["red"].dtype == np.uint16 and quality.dtype == np.uint8


def test_fuse_fills_gaps_from_the_second_tile():
    a_bands = {b: np.array([[5, 0]], np.uint16) for b in ("blue", "green", "red", "nir", "swir16", "swir22")}
    b_bands = {b: np.array([[7, 9]], np.uint16) for b in ("blue", "green", "red", "nir", "swir16", "swir22")}
    bands, quality = fuse((a_bands, np.array([[4, 0]], np.uint8)), (b_bands, np.array([[5, 6]], np.uint8)))
    assert bands["red"].tolist() == [[5, 9]]
    assert quality.tolist() == [[4, 6]]
    assert fuse(None, (b_bands, np.array([[5, 6]], np.uint8)))[0] is b_bands


class FakeClient:
    def __init__(self, items, fail=False):
        self.items, self.fail, self.calls = items, fail, []

    def search(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise ConnectionError("down")
        return SimpleNamespace(items=lambda: iter(self.items))


def test_search_falls_back_to_earth_search():
    pc, es = FakeClient([], fail=True), FakeClient([item()])
    clients = {"planetarycomputer": pc, "earth-search": es}
    src = Sentinel2(open_client=lambda url: next(c for k, c in clients.items() if k in url))
    passes = src.search(AREA, date(2026, 11, 1), date(2026, 11, 30))
    assert [p.id for p in passes] == ["20261113-S2A"]
    assert passes[0].items[0][0] == "es"
    q = es.calls[0]
    assert q["datetime"] == "2026-11-01T00:00:00Z/2026-11-30T23:59:59Z"
    assert q["query"] == {"eo:cloud_cover": {"lt": 40}}
    assert q["bbox"] == pytest.approx(list(AREA.bbox()))


def test_search_failure_is_readable():
    src = Sentinel2(open_client=lambda url: FakeClient([], fail=True))
    with pytest.raises(SearchError, match="internet connection"):
        src.search(AREA, date(2026, 11, 1), date(2026, 11, 30))


def test_download_estimate_grows_with_the_box():
    src = Sentinel2(open_client=lambda url: None)
    small = src.pass_megabytes(AREA.grid(10))
    big = src.pass_megabytes(Area(lat=-25.74, lon=28.2119, width_km=20).grid(10))
    assert 1 < small < 10
    assert big > 3 * small
