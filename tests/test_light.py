"""Steady light: the flicker goes, real changes stay."""

from datetime import date, timedelta

import numpy as np
import pytest
from fakes import AREA, FakeSource, engines_for, make_pass
from PIL import Image

from satlapse import light
from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.models import RunConfig
from satlapse.pipeline import Pipeline
from satlapse.runs import RunStore
from satlapse.sources.base import CLOUD_HIGH, VEGETATION

SHAPE = (90, 160)
CLEAR = np.full(SHAPE, VEGETATION, np.uint8)
DAY = date(2026, 1, 5)


def ground(seed=1):
    """A patchy landscape, reflectance x 10 000."""
    blocks = np.random.default_rng(seed).uniform(400, 2400, (9, 16)).astype(np.float32)
    return np.kron(blocks, np.ones((10, 10), np.float32))


def evened(pictures, guides=None, days=10, qualities=None, max_days=light.MAX_DAYS):
    qualities = qualities or [CLEAR] * len(pictures)
    samples = [light.sample([p], q, DAY + timedelta(days=days * i))
               for i, (p, q) in enumerate(zip(pictures, qualities, strict=True))]
    fits = light.match(samples, guides or [True] * len(pictures), max_days)
    return [light.adjust(p[None], f)[0] for p, f in zip(pictures, fits, strict=True)], fits


def test_flicker_from_haze_goes():
    land = ground()
    haze = [(1.0, 0), (0.85, 300), (1.1, -50), (0.95, 120), (1.0, 0), (0.8, 400), (1.05, 0), (1.0, 60)]
    raw = [land * g + o for g, o in haze]
    out, _ = evened(raw)
    jump = lambda seq: np.mean([np.abs(b - a).mean() for a, b in zip(seq, seq[1:], strict=False)])  # noqa: E731
    assert jump(out) < jump(raw) / 4


def test_a_real_change_in_part_of_the_picture_stays():
    before, after = ground(), ground()
    after[20:50, 30:80] = 3500  # something is built there
    raw = [before * 1.0, before * 0.9 + 200, before, after * 1.1, after * 0.9 + 100, after]
    out, _ = evened(raw)
    built = [float(p[20:50, 30:80].mean()) for p in out]
    assert max(built[:3]) < 1900 and min(built[3:]) > 3000
    rest = [float(p[60:, 90:].mean()) for p in out]
    assert max(rest) - min(rest) < 120


def test_a_slow_change_of_the_whole_picture_stays():
    land = ground()
    raw = [land + 60 * i for i in range(12)]  # the dry season, say
    out, _ = evened(raw)
    change = out[-1].mean() - out[0].mean()
    assert change > 0.7 * 60 * 11  # the first and last frames lean a little towards their neighbours
    steps = np.diff([p.mean() for p in out])
    assert (steps > 0).all()


def test_cloudy_frames_are_matched_but_never_a_guide():
    land = ground()
    cloud = CLEAR.copy()
    cloud[:40] = CLOUD_HIGH
    hazy = land * 0.8 + 900
    hazy[:40] = 8000
    raw = [land, land, hazy, land, land]
    out, fits = evened(raw, guides=[True, True, False, True, True], qualities=[CLEAR, CLEAR, cloud, CLEAR, CLEAR])
    assert np.abs(out[2][45:] - land[45:]).mean() < 30
    for i in (0, 1, 3, 4):
        assert fits[i][0] == pytest.approx((1.0, 0.0), abs=1e-2)


def test_frames_without_a_guide_stay_as_they_are():
    land = ground()
    _, fits = evened([land, land * 1.2], days=200)  # another season
    assert fits == [[], []]
    _, fits = evened([land, land * 1.2], days=365, max_days=None)  # yearly blends
    assert all(fits)
    _, fits = evened([land])
    assert fits == [[]]
    mostly_cloud = np.where(np.arange(90)[:, None] < 80, CLOUD_HIGH, CLEAR).astype(np.uint8)
    _, fits = evened([land] * 3, guides=[True, False, True], qualities=[CLEAR, mostly_cloud, CLEAR])
    assert fits[1] == []


def test_flat_pictures_and_small_boxes_work():
    out, _ = evened([np.full(SHAPE, v, np.uint16) for v in (1000, 1300, 1000)])
    assert np.isfinite(out).all()
    tiny = light.sample([np.ones((1, 400), np.float32)], np.full((1, 400), VEGETATION, np.uint8), DAY)
    assert tiny.values.shape == (1, 1, 400)


# ---------------------------------------------------------------- in a run

class HazySource(FakeSource):
    """The same ground every time, under haze that comes and goes."""

    def load(self, p, grid):
        scene = super().load(p, grid)
        rng = np.random.default_rng(1)
        land = np.kron(rng.uniform(400, 2400, (13, 20)), np.ones((13, 15)))[:grid.shape[0], :grid.shape[1]]
        haze = 700 if p.date.day % 2 else 0
        for b in scene.bands:
            scene.bands[b] = (land * (1 - haze / 5000) + haze).astype(np.uint16)
        return scene


@pytest.fixture
def hazy(tmp_path):
    passes = [make_pass(f"2026-01-{d:02d}") for d in (2, 5, 8, 11, 14, 17, 20)]
    store = RunStore(tmp_path / "runs")
    return store, Pipeline(Catalog(engines=engines_for(HazySource(passes))), SceneCache(tmp_path / "cache"), store)


def flicker(store, run):
    means = [np.asarray(Image.open(store.path(run["id"]) / f["image"]).convert("RGB"))[:300].mean() for f in run["frames"]]
    return np.abs(np.diff(means)).mean()


def test_runs_are_steady_unless_you_say_no(hazy):
    store, pipeline = hazy
    base = {"area": AREA, "start": date(2026, 1, 1), "end": date(2026, 1, 31)}
    steady, raw = (pipeline.run(RunConfig(**base, **more)) for more in ({}, {"steady": False}))
    assert flicker(store, steady) < flicker(store, raw) / 4

    # and it can be changed later, both ways
    changed = pipeline.render(raw["id"], steady=True)
    assert changed["config"]["steady"] is True and changed["config"]["view"] == "natural"
    assert flicker(store, changed) == pytest.approx(flicker(store, steady))
    assert flicker(store, pipeline.render(raw["id"], steady=False)) > 4 * flicker(store, steady)


def test_older_runs_stay_as_they_were_until_you_switch(hazy):
    store, pipeline = hazy
    run = pipeline.run(RunConfig(area=AREA, start=date(2026, 1, 1), end=date(2026, 1, 31), steady=False))
    del run["config"]["steady"]  # as written by 0.1.0
    for f in run["frames"]:
        (store.path(run["id"]) / f.pop("stamp")).unlink()
    store.write(run["id"], run)
    after = pipeline.render(run["id"], "infrared")
    assert after["config"]["steady"] is False
    assert all((store.path(run["id"]) / f["stamp"]).is_file() for f in after["frames"])
