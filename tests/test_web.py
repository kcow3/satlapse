import httpx
import pytest
from fastapi.testclient import TestClient

from satlapse.geocode import Geocoder
from satlapse.settings import Settings
from satlapse.web.app import create_app


@pytest.fixture
def client(tmp_path):
    def handler(request):
        if request.url.params.get("q") == "fail":
            return httpx.Response(503)
        return httpx.Response(200, json=[{"display_name": "Pretoria, South Africa", "lat": "-25.7", "lon": "28.2", "type": "city"}])

    geo = Geocoder("https://nominatim.example/search", httpx.Client(transport=httpx.MockTransport(handler)), min_interval=0)
    app = create_app(Settings(data_dir=tmp_path), geocoder=geo)
    return TestClient(app)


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
