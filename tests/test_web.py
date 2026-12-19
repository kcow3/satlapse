import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from satlapse.geocode import Geocoder
from satlapse.settings import Settings
from satlapse.web import app as app_module
from satlapse.web.app import create_app


@pytest.fixture
def client(tmp_path):
    def handler(request):
        if request.url.params.get("q") == "fail":
            return httpx.Response(503)
        return httpx.Response(200, json=[{"display_name": "Pretoria, South Africa", "lat": "-25.7", "lon": "28.2", "type": "city"}])

    geo = Geocoder("https://nominatim.example/search", httpx.Client(transport=httpx.MockTransport(handler)), min_interval=0)
    app = create_app(Settings(data_dir=tmp_path), geocoder=geo)
    return TestClient(app, base_url="http://127.0.0.1:8000")


PLACE = {"name": "Union Buildings", "area": {"lat": -25.74, "lon": 28.2119, "width_km": 3, "aspect": "16:9"}}


def test_page_and_static_are_not_cached(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "satlapse" in r.text
    assert r.headers["cache-control"] == "no-cache"
    r = client.get("/static/js/app.js")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"


def test_vendored_maplibre_is_served_with_licence(client):
    assert client.get("/static/vendor/maplibre/maplibre-gl.mjs").status_code == 200
    assert client.get("/static/vendor/maplibre/maplibre-gl-worker.mjs").status_code == 200
    assert "MapLibre" in client.get("/static/vendor/maplibre/LICENSE.txt").text


def test_config(client):
    c = client.get("/api/config").json()
    assert {s["key"] for s in c["sources"]} == {"sentinel-2", "landsat"}
    assert [v["key"] for v in c["views"]] == ["natural", "infrared", "plants", "water", "builtup"]
    assert c["limits"]["max_side_km"] == 25
    assert c["defaults"]["name"] == "Union Buildings, Pretoria"
    assert "s2cloudless_3857" in c["map"]["satellite"]["tiles"]
    assert "CC BY 4.0" in c["map"]["satellite"]["attribution"]


def test_places_round_trip(client, tmp_path):
    assert client.get("/api/places").json() == []
    r = client.put("/api/places", json=[PLACE])
    assert r.status_code == 200
    assert client.get("/api/places").json()[0]["name"] == "Union Buildings"
    assert (tmp_path / "places.json").exists()


def test_invalid_place_gives_readable_400(client):
    bad = {**PLACE, "area": {**PLACE["area"], "width_km": 40}}
    r = client.put("/api/places", json=[bad])
    assert r.status_code == 400
    assert "limit is 25 km" in r.json()["detail"]


def test_geocode(client):
    r = client.get("/api/geocode", params={"q": "pretoria"})
    assert r.status_code == 200
    body = r.json()
    assert body["results"][0]["name"] == "Pretoria"
    assert "OpenStreetMap" in body["attribution"]


def test_geocode_failure_is_502_with_message(client):
    r = client.get("/api/geocode", params={"q": "fail"})
    assert r.status_code == 502
    assert "error" in r.json()["detail"]


def test_geocode_needs_a_query(client):
    assert client.get("/api/geocode").status_code == 400


@pytest.fixture
def imagery_client(tmp_path):
    from datetime import date as _date

    from fakes import FakeSource, engines_for, make_pass

    from satlapse.catalog import Catalog

    src = FakeSource([make_pass("2026-01-05", cloud=0.5), make_pass("2026-01-10", cloud=30)])
    app = create_app(Settings(data_dir=tmp_path), catalog=Catalog(engines=engines_for(src)))
    body = {"area": PLACE["area"], "start": _date(2026, 1, 1).isoformat(), "end": _date(2026, 1, 31).isoformat()}
    return TestClient(app, base_url="http://127.0.0.1:8000"), body


def test_estimate(imagery_client):
    client, body = imagery_client
    r = client.post("/api/estimate", json=body)
    assert r.status_code == 200
    e = r.json()
    assert (e["passes"], e["expected"], e["unit"]) == (2, 1, "clear frames")
    assert e["buckets"] == [{"key": "2026-01", "label": "Jan 2026", "clear": 1, "cloudy": 1}]


def test_estimate_rejects_bad_settings_readably(imagery_client):
    client, body = imagery_client
    r = client.post("/api/estimate", json={**body, "start": "2015-01-01"})
    assert r.status_code == 400
    assert "Sentinel-2 data starts in 2017" in r.json()["detail"]


def test_estimate_search_failure_is_502(tmp_path):
    from satlapse.catalog import Catalog
    from satlapse.sources import SearchError
    from satlapse.sources.registry import SENTINEL2

    class Down:
        info = SENTINEL2

        def search(self, *a):
            raise SearchError("Could not search for Sentinel-2 imagery.")

    app = create_app(Settings(data_dir=tmp_path), catalog=Catalog(engines=lambda key: Down()))
    r = TestClient(app, base_url="http://127.0.0.1:8000").post("/api/estimate", json={"area": PLACE["area"], "start": "2026-01-01", "end": "2026-01-31"})
    assert r.status_code == 502
    assert "Could not search" in r.json()["detail"]



def test_every_button_explains_itself():
    static = Path(app_module.__file__).parent / "static"
    page = (static / "index.html").read_text(encoding="utf-8")
    sources = [page, *(p.read_text(encoding="utf-8") for p in (static / "js").glob("*.js"))]
    assert not any(re.search(r'\btitle="', s) for s in sources)  # data-tip instead: also for keyboard users
    icon_buttons = [b for s in sources for b in re.findall(r'<(?:button|a) class="(?:icon|tool)-btn".*?>', s, re.S)]
    assert len(icon_buttons) > 10
    for b in icon_buttons:
        assert "aria-label=" in b and ("data-tip=" in b or 'aria-label="Close"' in b), b
    for b in re.findall(r'<button class="help".*?>', page):
        assert "aria-label=" in b and "data-help=" in b, b
