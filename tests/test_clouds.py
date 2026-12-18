import numpy as np
import pytest

from satlapse.clouds import cloud_cores, pct, screen
from satlapse.sources.base import CLOUD_HIGH, CLOUD_MEDIUM, NO_DATA, SHADOW, VEGETATION

SHAPE = (100, 200)


def clear():
    return np.full(SHAPE, VEGETATION, np.uint8)


def test_clear_pass_is_kept():
    v = screen(clear())
    assert v.keep and v.reason == "Clear"
    assert (v.coverage, v.bad, v.core) == (1.0, 0.0, 0.0)


def test_big_cloud_is_dropped():
    q = clear()
    q[:30] = CLOUD_MEDIUM
    v = screen(q)
    assert not v.keep
    assert v.reason == "Cloud or shadow over 30% of the box"


def test_shadow_counts_as_bad():
    q = clear()
    q[:10] = SHADOW
    assert not screen(q).keep  # 10% > 5%
    assert screen(q, "relaxed").keep  # 10% < 15%


def test_small_solid_cloud_is_dropped_but_specks_are_not():
    q = clear()
    q[40:52, 90:102] = CLOUD_HIGH  # 144 px = 0.7%, solid
    v = screen(q)
    assert not v.keep and "small, solid cloud" in v.reason

    q = clear()
    q[::7, ::7] = CLOUD_HIGH  # 2% scattered single pixels, e.g. bright roofs
    v = screen(q)
    assert v.core == 0
    assert v.keep and v.reason.startswith("Clear (")


def test_partly_seen_box_is_dropped():
    q = clear()
    q[:, :20] = NO_DATA
    v = screen(q)
    assert not v.keep and v.reason == "The satellite only saw 90% of the box"


def test_cores_treat_the_edge_as_cloud():
    q = np.full((3, 3), CLOUD_HIGH, np.uint8)
    assert cloud_cores(q).all()
    q[1, 1] = VEGETATION
    assert cloud_cores(q).sum() == 4  # the corners: their neighbours are edge or cloud


@pytest.mark.parametrize("level", ["relaxed", "balanced", "strict"])
def test_strictness_levels_get_stricter(level):
    q = clear()
    q[:3] = SHADOW  # 3%: fine for relaxed (15%) and balanced (5%), too much for strict (1%)
    expected = {"relaxed": True, "balanced": True, "strict": False}
    assert screen(q, level).keep is expected[level]


def test_pct():
    assert pct(0.004) == "0.4%"
    assert pct(0.23) == "23%"
