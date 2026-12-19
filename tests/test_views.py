"""Views: how each one colours a scene, the legend on the frame, and re-rendering a finished run."""

import threading
from datetime import date

import numpy as np
import pytest
from fakes import AREA, FakeSource, engines_for, make_pass, make_scene
from fastapi.testclient import TestClient
from PIL import Image

from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.models import RunConfig
from satlapse.pipeline import Cancelled, Pipeline, RunError
from satlapse.render import INDEX, NO_DATA_RGB, WATER_RGB, frame_image, ramp, view_image
from satlapse.runs import RunStore
from satlapse.settings import Settings
from satlapse.views import VIEWS
from satlapse.web.app import create_app

SHAPE = (30, 40)


def scene(**bands):
    s = make_scene(make_pass("2026-01-05"), SHAPE)
    for b, v in bands.items():
        s.bands[b][:] = v
    return s


def test_every_view_draws_every_pixel():
    s = scene()
    s.quality[:2] = 0
    s.bands["red"][:2] = 0
    for key in VIEWS:
        rgb = view_image(s, key)
        assert rgb.shape == (*SHAPE, 3) and rgb.dtype == np.uint8
        assert (rgb[:2] == NO_DATA_RGB).all()
    with pytest.raises(ValueError):
        view_image(s, "sparkly")


def test_infrared_makes_plants_red():
    rgb = view_image(scene(nir=4000, red=400, green=600), "infrared")
    assert (rgb[..., 0] > 200).all() and (rgb[..., 1] < 120).all()


def test_plant_health_follows_its_legend():
    lush = view_image(scene(nir=4000, red=300, green=600), "plants")[5, 5]  # NDVI 0.86
    bare = view_image(scene(nir=2200, red=2000, green=1800), "plants")[5, 5]  # NDVI 0.05
    assert lush[1] < bare[1] and lush[0] < bare[0]  # darker green vs pale
    stops = ramp(VIEWS["plants"].legend.stops, np.array([0.0, 1.0]))
    assert np.allclose(stops[0], [241, 246, 238]) and np.allclose(stops[1], [20, 90, 34])


def test_water_is_neutral_where_the_view_says_nothing_about_it():
    water = dict(green=800, nir=300, red=500, swir16=100)  # NDWI 0.45
    assert (view_image(scene(**water), "plants") == WATER_RGB).all()
    assert (view_image(scene(**water), "builtup") == WATER_RGB).all()
    w = view_image(scene(**water), "water")[5, 5]
    assert w[2] > w[0] + 60  # blue in the water view


def test_index_ranges_are_inside_minus_one_to_one():
    for a, b, low, high in INDEX.values():
        assert -1 <= low < high <= 1


def test_legend_is_stamped_on_index_views_only():
    rgb = np.full((169, 300, 3), 60, np.uint8)
    plain, _ = frame_image(rgb, "2026-01-05", "credit", "natural")
    plants, _ = frame_image(rgb, "2026-01-05", "credit", "plants")
    corner = (plain.width - 120, 0, plain.width, 60)
    assert np.asarray(plain.crop(corner)).std() < 1
    assert np.asarray(plants.crop(corner)).std() > 5
    assert plain.size == plants.size


# ---------------------------------------------------------------- re-render

@pytest.fixture
def made(tmp_path):
    passes = [make_pass("2026-01-05"), make_pass("2026-01-10", kind="cloudy"), make_pass("2026-01-20")]
    store = RunStore(tmp_path / "runs")
    pipeline = Pipeline(Catalog(engines=engines_for(FakeSource(passes))), SceneCache(tmp_path / "cache"), store)
    base = {"name": "Union Buildings", "area": AREA, "start": date(2026, 1, 1), "end": date(2026, 1, 31)}
    return store, pipeline, base


def pixels(store, run_id, rel):
    return np.asarray(Image.open(store.path(run_id) / rel))


@pytest.mark.parametrize("mode", ["dates", "monthly"])
def test_rerender_changes_pictures_and_keeps_choices(made, mode):
    store, pipeline, base = made
    run = pipeline.run(RunConfig(**base, mode=mode))
    rid, first = run["id"], run["frames"][0]
    before = pixels(store, rid, first["image"])
    store.set_included(rid, {first["id"]: not first["include"]})

    seen = []
    pipeline.render(rid, "plants", progress=seen.append)
    after = store.read(rid)
    assert after["config"]["view"] == "plants"
    assert after["frames"][0]["include"] is (not first["include"])  # your choices stay
    assert not np.array_equal(before, pixels(store, rid, first["image"]))
    n = len(run["frames"])
    assert [(p.stage, p.done) for p in seen] == [(s, i + 1) for s in ("check", "frames") for i in range(n)]
    assert not (store.path(rid) / ".render").exists()


def test_cancelled_rerender_changes_nothing(made):
    store, pipeline, base = made
    run = pipeline.run(RunConfig(**base))
    rid = run["id"]
    before = pixels(store, rid, run["frames"][0]["image"])
    stop = threading.Event()
    with pytest.raises(Cancelled):
        pipeline.render(rid, "water", progress=lambda p: stop.set(), cancel=stop)
    assert store.read(rid)["config"]["view"] == "natural"
    assert np.array_equal(before, pixels(store, rid, run["frames"][0]["image"]))


def test_rerender_without_the_cache_says_so(made, tmp_path):
    store, pipeline, base = made
    rid = pipeline.run(RunConfig(**base))["id"]
    for f in (tmp_path / "cache").rglob("*.npz"):
        f.unlink()
    with pytest.raises(RunError, match="no longer on this computer"):
        pipeline.render(rid, "infrared")


def test_a_run_can_start_in_any_view(made):
    store, pipeline, base = made
    run = pipeline.run(RunConfig(**base, view="builtup"))
    assert run["config"]["view"] == "builtup"


def test_render_route(tmp_path):
    passes = [make_pass("2026-01-05"), make_pass("2026-01-20")]
    app = create_app(Settings(data_dir=tmp_path), catalog=Catalog(engines=engines_for(FakeSource(passes))))
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    client.post("/api/runs", json={"area": AREA, "start": "2026-01-01", "end": "2026-01-31"})
    app.state.jobs.wait(30)
    rid = app.state.jobs.current.run_id

    assert client.post(f"/api/runs/{rid}/render", json={"view": "sparkly"}).status_code == 400
    assert client.post(f"/api/runs/{rid}/render", json={}).status_code == 400
    assert client.post("/api/runs/20200101-000000/render", json={"view": "water"}).status_code == 404
    r = client.post(f"/api/runs/{rid}/render", json={"view": "water"})
    assert r.status_code == 202 and r.json()["kind"] == "render"
    app.state.jobs.wait(30)
    job = client.get("/api/jobs/current").json()
    assert job["status"] == "done" and job["result"] == {"run_id": rid, "view": "water", "steady": True, "changed": "view"}
    assert client.get(f"/api/runs/{rid}").json()["config"]["view"] == "water"
