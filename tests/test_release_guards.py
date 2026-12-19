"""Safety around the edges: only satlapse's own page may use the API, and files are swapped safely."""

import os

import pytest
from fastapi.testclient import TestClient

from satlapse import files
from satlapse.places import PlaceStore
from satlapse.settings import Settings
from satlapse.web.app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path))


@pytest.mark.parametrize("base", ["http://127.0.0.1:8000", "http://localhost:8001", "http://[::1]:8000"])
def test_this_computer_is_served(app, base):
    assert TestClient(app, base_url=base).get("/api/places").status_code == 200


@pytest.mark.parametrize("base", ["http://evil.example", "http://127.0.0.1.evil.example:8000", "http://localhost.evil.example"])
def test_other_host_names_are_refused(app, base):
    client = TestClient(app, base_url=base)
    for path in ("/", "/api/places", "/static/js/app.js"):
        assert client.get(path).status_code == 403


def test_other_websites_cannot_send_commands(app):
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    cancel = "/api/jobs/current/cancel"
    for origin in ("https://evil.example", "null", "http://127.0.0.1:9999"):
        assert client.post(cancel, headers={"Origin": origin}).status_code == 403
        assert client.put("/api/places", json=[], headers={"Origin": origin}).status_code == 403
    assert client.post(cancel, headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200
    assert client.post(cancel).status_code == 200  # curl and scripts send no Origin


def test_replace_waits_out_a_short_lock(tmp_path, monkeypatch):
    src, dst = tmp_path / "new", tmp_path / "old"
    src.write_text("new")
    dst.write_text("old")
    real, calls = os.replace, []

    def locked_twice(a, b):
        calls.append(a)
        if len(calls) < 3:
            raise PermissionError("in use")
        real(a, b)

    monkeypatch.setattr(files, "WAIT", 0)
    monkeypatch.setattr(files.os, "replace", locked_twice)
    files.replace(src, dst)
    assert dst.read_text() == "new" and len(calls) == 3


def test_replace_gives_up_on_a_lasting_lock(tmp_path, monkeypatch):
    def locked(a, b):
        raise PermissionError("in use")

    monkeypatch.setattr(files, "WAIT", 0)
    monkeypatch.setattr(files.os, "replace", locked)
    with pytest.raises(PermissionError):
        files.replace(tmp_path / "a", tmp_path / "b")


def test_a_damaged_places_file_is_kept(tmp_path):
    path = tmp_path / "places.json"
    path.write_text('[{"name": "Home", ', encoding="utf-8")
    store = PlaceStore(path)
    assert store.load() == []
    store.save([])
    assert "Home" in (tmp_path / "places.broken.json").read_text(encoding="utf-8")
