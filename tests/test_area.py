import math

import pytest
from pydantic import ValidationError

from satlapse.area import MAX_SIDE_KM, Area


def test_height_follows_aspect():
    assert Area(lat=0, lon=0, width_km=16, aspect="16:9").height_km == pytest.approx(9)
    assert Area(lat=0, lon=0, width_km=3, aspect="1:1").height_km == pytest.approx(3)
    assert Area(lat=0, lon=0, width_km=9, aspect="9:16").height_km == pytest.approx(16)


def test_bbox_is_centred_and_sized():
    a = Area(lat=-25.74, lon=28.2119, width_km=3, aspect="16:9")
    w, s, e, n = a.bbox()
    assert (w + e) / 2 == pytest.approx(a.lon)
    assert (s + n) / 2 == pytest.approx(a.lat)
    assert (n - s) * 111.32 == pytest.approx(a.height_km)
    assert (e - w) * 111.32 * math.cos(math.radians(a.lat)) == pytest.approx(3)


@pytest.mark.parametrize(
    ("lat", "lon", "epsg"),
    [(-25.74, 28.2119, 32735), (51.5, -0.12, 32630), (0.0, -180.0, 32601), (10, 179.99, 32660)],
)
def test_utm_epsg(lat, lon, epsg):
    assert Area(lat=lat, lon=lon, width_km=3).utm_epsg() == epsg


def test_pixels_at_resolution():
    a = Area(lat=-25.74, lon=28.2119, width_km=3, aspect="16:9")
    assert a.pixels(10) == (300, 169)
    assert a.pixels(30) == (100, 56)


def test_size_limits_apply_to_the_long_side():
    Area(lat=0, lon=0, width_km=MAX_SIDE_KM, aspect="16:9")
    with pytest.raises(ValidationError, match="long side"):
        Area(lat=0, lon=0, width_km=20, aspect="9:16")  # 35.6 km tall
    with pytest.raises(ValidationError, match="short side"):
        Area(lat=0, lon=0, width_km=0.5, aspect="16:9")  # 0.28 km tall


@pytest.mark.parametrize("lat", [-81, 85])
def test_latitude_outside_utm_range_is_refused(lat):
    with pytest.raises(ValidationError):
        Area(lat=lat, lon=0, width_km=3)


def test_unknown_aspect_is_refused():
    with pytest.raises(ValidationError):
        Area(lat=0, lon=0, width_km=3, aspect="4:3")


def test_grid_matches_the_box_and_snaps_to_pixels():
    a = Area(lat=-25.74, lon=28.2119, width_km=3, aspect="16:9")
    g = a.grid(10)
    assert (g.width, g.height) == a.pixels(10) == (300, 169)
    assert g.shape == (169, 300)
    assert g.epsg == 32735
    assert g.west % 10 == 0 and g.north % 10 == 0
    w, s, e, n = g.bounds()
    assert (e - w, n - s) == (3000, 1690)
    assert g.id == a.grid(10).id and len(g.id) == 12
    assert g.id != a.grid(30).id
