"""Cache, catalog, render, runs, pipeline and estimate, with the fake source (no network)."""

import functools
import json
import threading
from datetime import date

import numpy as np
import pytest
from fakes import AREA, FakeSource, engines_for, make_pass, make_scene
from PIL import Image

from satlapse.area import Area
from satlapse.blend import select
from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.estimate import buckets, estimate
from satlapse.models import RunConfig
from satlapse.pipeline import Cancelled, Pipeline, RunError
from satlapse.render import NO_DATA_RGB, frame_image, natural, scale_factor, thumbnail
from satlapse.runs import RunStore
from satlapse.sources import NotAvailable


def config(**kw):
    base = {"name": "Union Buildings", "area": AREA, "start": date(2026, 1, 1), "end": date(2026, 3, 31)}
    return RunConfig(**{**base, **kw})


@pytest.fixture
def world(tmp_path):
    passes = [
        make_pass("2026-01-05", cloud=0.5),
        make_pass("2026-01-10", cloud=30, kind="cloudy"),
        make_pass("2026-02-04", cloud=2, kind="speck"),
        make_pass("2026-02-09", cloud=1),
        make_pass("2026-02-09", platform="Sentinel-2B", cloud=1),  # same day, second satellite
        make_pass("2026-03-01", cloud=4, kind="flaky"),
        make_pass("2026-03-11", cloud=3, kind="edge"),
    ]
    src = FakeSource(passes)
    catalog = Catalog(engines=engines_for(src))
    cache = SceneCache(tmp_path / "cache")
    store = RunStore(tmp_path / "runs")
    pipeline = Pipeline(catalog, cache, store, sleep=lambda s: None)
    return src, catalog, cache, store, pipeline


# ---------------------------------------------------------------- cache

def test_cache_round_trip(tmp_path, world):
    cache = SceneCache(tmp_path / "c")
    grid = Area(**AREA).grid(10)
    p = make_pass("2026-01-05")
    scene = make_scene(p, grid.shape, "speck")
    cache.save("sentinel-2", grid, scene)
    assert cache.has("sentinel-2", grid, p.id)
    back = cache.load("sentinel-2", grid, p.id)
    assert back.acquired == p.acquired and back.platform == "Sentinel-2A"
    assert np.array_equal(back.quality, scene.quality)
    assert np.array_equal(back.bands["swir22"], scene.bands["swir22"])
    assert np.array_equal(cache.load_quality("sentinel-2", grid, p.id), scene.quality)
    assert not list(cache.path("sentinel-2", grid, p.id).parent.glob("*.tmp"))


def test_damaged_cache_file_is_dropped(tmp_path):
    cache = SceneCache(tmp_path)
    grid = Area(**AREA).grid(10)
    path = cache.path("sentinel-2", grid, "20260105-S2A")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a zip")
    assert cache.load("sentinel-2", grid, "20260105-S2A") is None
    assert not path.exists()


# ---------------------------------------------------------------- catalog

def test_catalog_reuses_searches_and_applies_season_after(world):
    src, catalog, *_ = world
    a = Area(**AREA)
    assert len(catalog.passes("sentinel-2", a, date(2026, 1, 1), date(2026, 3, 31))) == 7
    assert [p.date.month for p in catalog.passes("sentinel-2", a, date(2026, 1, 1), date(2026, 3, 31), [2])] == [2, 2, 2]
    assert src.searches == 1


def test_catalog_expires(world):
    src = world[0]
    now = [0.0]
    catalog = Catalog(engines=engines_for(src), ttl=10, clock=lambda: now[0])
    a = Area(**AREA)
    catalog.passes("sentinel-2", a, date(2026, 1, 1), date(2026, 3, 31))
    now[0] = 11
    catalog.passes("sentinel-2", a, date(2026, 1, 1), date(2026, 3, 31))
    assert src.searches == 2


def test_landsat_has_an_engine(world):
    assert world[1].engine("landsat").info.key == "landsat"


# ---------------------------------------------------------------- render

def test_natural_colour_and_gaps():
    p = make_pass("2026-01-05")
    scene = make_scene(p, (10, 20), "edge")
    rgb = natural(scene)
    assert rgb.shape == (10, 20, 3) and rgb.dtype == np.uint8
    assert tuple(rgb[0, 0]) == NO_DATA_RGB
    assert 0 < rgb[0, 19, 0] < 255


@pytest.mark.parametrize(("w", "h", "f"), [(300, 169, 4), (1364, 767, 1), (100, 56, 11), (169, 300, 4), (2500, 1406, 1)])
def test_scale_factor(w, h, f):
    assert scale_factor(w, h) == f


@pytest.mark.parametrize("shape", [(169, 300), (300, 169), (56, 100)])
def test_frames_are_enlarged_and_stamped(shape):
    rgb = np.full((*shape, 3), 90, np.uint8)
    img = frame_image(rgb, "2026-11-13", "Contains modified Copernicus Sentinel data 2026")
    assert img.width == shape[1] * scale_factor(shape[1], shape[0])
    px = np.asarray(img)
    assert (px == 255).any() and (px == 0).any()  # white text with a black outline
    assert thumbnail(img).width == 320


# ---------------------------------------------------------------- runs

def test_run_store_ids_and_pruning(tmp_path):
    store = RunStore(tmp_path, keep=3)
    (tmp_path / "keep-me").mkdir(parents=True)
    ids = [store.create()[0] for _ in range(5)]
    assert len(set(ids)) == 5
    assert len(store.ids()) == 3
    assert (tmp_path / "keep-me").exists()  # only run folders are ever pruned
    with pytest.raises(ValueError):
        store.path("../etc")


# ---------------------------------------------------------------- pipeline

def test_pipeline_makes_frames_with_verdicts(world):
    src, catalog, cache, store, pipeline = world
    seen = []
    data = pipeline.run(config(), progress=seen.append)
    assert data["status"] == "done"
    frames = {f["id"]: f for f in data["frames"]}
    assert frames["20260105-S2A"]["keep"] and frames["20260105-S2A"]["reason"] == "Clear"
    assert "Cloud or shadow" in frames["20260110-S2A"]["reason"]
    assert "small, solid cloud" in frames["20260204-S2A"]["reason"]
    assert "only saw" in frames["20260311-S2A"]["reason"]
    assert frames["20260301-S2A"]["keep"]  # failed once, retried
    same_day = [frames["20260209-S2A"], frames["20260209-S2B"]]
    assert sum(f["keep"] for f in same_day) == 1
    assert any(f["reason"].startswith("Same day as a clearer pass") for f in same_day)
    assert all(f["include"] == f["keep"] for f in frames.values())

    s = data["stats"]
    assert (s["passes"], s["downloaded"], s["cached"], s["kept"], s["dropped"]) == (7, 7, 0, 3, 4)
    folder = store.path(data["id"])
    on_disk = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert on_disk["title"] == "Union Buildings" and on_disk["config"]["strict"] == "balanced"
    img = Image.open(folder / frames["20260105-S2A"]["image"])
    assert img.size == (1200, 676)
    assert (folder / frames["20260105-S2A"]["thumb"]).exists()
    assert {p.stage for p in seen} == {"find", "download", "frames"}
    assert {p.run_id for p in seen if p.stage == "frames"} == {data["id"]}
    assert [p.frame["id"] for p in seen if p.frame] == [f["id"] for f in data["frames"]]
    assert {f["why"] for f in data["frames"]} == {"clear", "cloud", "core", "gaps", "same-day"}


def test_second_run_uses_the_cache(world):
    src, catalog, cache, store, pipeline = world
    pipeline.run(config())
    loads = len(src.loads)
    data = pipeline.run(config(strict="relaxed"))
    assert len(src.loads) == loads
    assert data["stats"]["cached"] == 7


def test_failed_downloads_are_reported(world):
    src, catalog, cache, store, pipeline = world
    src.passes.append(make_pass("2026-03-21", kind="broken"))
    data = pipeline.run(config())
    assert "connection reset" in data["stats"]["failed"]["20260321-S2A"]
    assert "20260321-S2A" not in {f["id"] for f in data["frames"]}


def test_nothing_found_is_a_readable_error(world):
    with pytest.raises(RunError, match="No passes found"):
        world[4].run(config(start=date(2025, 1, 1), end=date(2025, 2, 1)))


def test_other_views_are_not_ready_yet(world):
    with pytest.raises(NotAvailable, match="later update"):
        world[4].run(config(view="plants"))


def test_cancel_stops_and_marks_the_run(world):
    src, catalog, cache, store, pipeline = world
    stop = threading.Event()

    def progress(p):
        if p.stage == "download" and p.done == 1:
            stop.set()

    with pytest.raises(Cancelled):
        pipeline.run(config(), progress=progress, cancel=stop)
    run = store.read(store.ids()[0])
    assert run["status"] == "cancelled"


# ---------------------------------------------------------------- estimate

def test_estimate_before_and_after_download(world):
    src, catalog, cache, store, pipeline = world
    e = estimate(config(), catalog, cache)
    assert (e["passes"], e["cached"]) == (7, 0)
    # catalogue guess: scene cloud <= 8% -> likely clear; one frame per day
    assert e["expected"] == 5 and e["unit"] == "clear frames"
    assert e["download_mb"] == 14.0 and e["runnable"]
    assert [b["label"] for b in e["buckets"]] == ["Jan 2026", "Feb 2026", "Mar 2026"]
    assert sum(b["clear"] + b["cloudy"] for b in e["buckets"]) == 7

    pipeline.run(config())
    e = estimate(config(), catalog, cache)
    assert e["cached"] == 7 and e["download_mb"] == 0
    assert e["expected"] == 3  # the real cloud check, from the cache


def test_estimate_messages(world):
    src, catalog, cache, *_ = world
    e = estimate(config(mode="yearly"), catalog, cache)
    assert e["unit"] == "years" and e["expected"] == 1 and e["runnable"]
    assert any("Very few" in m["text"] for m in e["messages"])
    e = estimate(config(view="plants"), catalog, cache)
    assert not e["runnable"]
    assert any(m["kind"] == "info" and "later update" in m["text"] for m in e["messages"])

    small = config(area={**AREA, "width_km": 1})
    assert any("Small area" in m["text"] for m in estimate(small, catalog, cache)["messages"])



def test_estimate_for_blends(world, monkeypatch):
    src, catalog, cache, *_ = world
    monkeypatch.setattr("satlapse.estimate.select", functools.partial(select, per_period=1))
    e = estimate(config(mode="monthly"), catalog, cache)
    assert (e["passes"], e["used"], e["unit"], e["expected"]) == (7, 3, "months", 3)
    assert e["download_mb"] == 6.0  # only the used passes are downloaded
    assert sum(b["clear"] + b["cloudy"] for b in e["buckets"]) == 7  # the chart shows every pass

    # two partly cloudy passes in one month can still make a clear blend
    src.passes[:] = [make_pass("2026-01-05", cloud=20), make_pass("2026-01-15", cloud=20)]
    e = estimate(config(mode="monthly", end=date(2026, 1, 31)), catalog, cache)
    assert e["expected"] == 1


def test_buckets_by_year_for_long_spans():
    c = config(source="landsat", start=date(2016, 3, 1), end=date(2020, 2, 1))
    b = buckets(c, [(date(2018, 5, 1), True), (date(2018, 6, 1), False)])
    assert [x["key"] for x in b] == ["2016", "2017", "2018", "2019", "2020"]
    assert b[2]["clear"] == 1 and b[2]["cloudy"] == 1
    assert len(buckets(config(start=date(2017, 3, 1), end=date(2020, 2, 1)), [])) == 36  # under 3.2 years: months
