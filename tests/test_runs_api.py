"""Runs in the app: the job runner, run and export routes, frame review, files and progress events."""

import json
import threading
from datetime import date

import pytest
from fakes import AREA, FakeSource, engines_for, make_pass, make_run
from fastapi.testclient import TestClient

from satlapse.catalog import Catalog
from satlapse.jobs import Busy, JobRunner
from satlapse.pipeline import Cancelled, RunError
from satlapse.settings import Settings
from satlapse.web.app import create_app

BODY = {"name": "Union Buildings", "area": AREA, "start": "2026-01-01", "end": "2026-01-31"}
PASSES = [make_pass("2026-01-05"), make_pass("2026-01-10", kind="cloudy"), make_pass("2026-01-20")]


# ---------------------------------------------------------------- job runner

def test_one_job_at_a_time_and_cancel():
    jobs = JobRunner()
    gate = threading.Event()

    def work(job):
        while not job.cancel.is_set():
            gate.wait(0.01)
        raise Cancelled

    job = jobs.start("run", "x", work)
    with pytest.raises(Busy):
        jobs.start("run", "y", work)
    assert jobs.cancel()
    jobs.wait(5)
    assert job.status == "cancelled" and not jobs.busy()
    assert not jobs.cancel()


@pytest.mark.parametrize(("error", "shown"), [
    (RunError("No passes found"), "No passes found"),
    (ValueError("boom"), "Something went wrong: boom"),
])
def test_failures_end_the_job_with_a_message(error, shown):
    jobs = JobRunner()

    def work(job):
        raise error

    job = jobs.start("run", "x", work)
    jobs.wait(5)
    assert job.status == "failed" and job.error == shown


def test_snapshots_send_only_new_frames():
    jobs = JobRunner()
    job = jobs.start("run", "x", lambda j: None)
    jobs.wait(5)
    job.add_frame({"id": "a"})
    job.add_frame({"id": "b"})
    assert [f["id"] for f in job.snapshot(since=1)["frames"]] == ["b"]
    assert job.snapshot()["frame_count"] == 2


# ---------------------------------------------------------------- web

@pytest.fixture
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path), catalog=Catalog(engines=engines_for(FakeSource(list(PASSES)))))


@pytest.fixture
def client(app):
    return TestClient(app, base_url="http://127.0.0.1:8000")


def make(client, app, body=BODY):
    r = client.post("/api/runs", json=body)
    assert r.status_code == 202, r.text
    app.state.jobs.wait(30)
    job = app.state.jobs.current
    assert job.status == "done", job.error
    return job.run_id


def test_config_says_what_works(client):
    features = client.get("/api/config").json()["features"]
    assert features["imagery"] and features["estimate"] and features["ffmpeg"] is False


def test_make_a_run_and_follow_it(client, app):
    run_id = make(client, app)
    job = client.get("/api/jobs/current").json()
    assert job["status"] == "done" and job["percent"] == 100 and job["run_id"] == run_id
    assert len(job["frames"]) == 3

    # the event stream replays the finished job, then ends
    with client.stream("GET", "/api/jobs/current/events") as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert events[-1]["status"] == "done" and events[-1]["frame_count"] == 3

    runs = client.get("/api/runs").json()
    assert [(r["id"], r["status"], r["frames"], r["included"]) for r in runs] == [(run_id, "done", 3, 2)]
    assert runs[0]["thumb"] == f"/files/runs/{run_id}/thumbs/20260105-S2A.webp"

    run = client.get(f"/api/runs/{run_id}").json()
    assert [f["why"] for f in run["frames"]] == ["clear", "cloud", "clear"]
    assert run["credits"] == {"2026": "Contains modified Copernicus Sentinel data 2026"}
    image = client.get(f"/files/runs/{run_id}/{run['frames'][0]['image']}")
    assert image.headers["content-type"] == "image/png"


def test_no_job_means_no_event_stream(client):
    assert client.get("/api/jobs/current/events").status_code == 204
    assert client.get("/api/jobs/current").json() == {"status": "idle"}


def test_runs_that_cannot_start(client, app):
    assert "Unknown view" in client.post("/api/runs", json={**BODY, "view": "sparkly"}).json()["detail"]
    assert client.post("/api/runs", json={**BODY, "start": "2015-01-01"}).status_code == 400
    r = client.post("/api/runs", json={**BODY, "start": "2025-01-01", "end": "2025-01-31"})
    assert r.status_code == 202
    app.state.jobs.wait(10)
    assert "No passes found" in client.get("/api/jobs/current").json()["error"]


def test_busy_is_409(client, app):
    gate = threading.Event()
    app.state.jobs.start("run", "slow", lambda job: gate.wait(5))
    try:
        r = client.post("/api/runs", json=BODY)
        assert r.status_code == 409 and "already being made" in r.json()["detail"]
    finally:
        gate.set()
        app.state.jobs.wait(5)


def test_frame_review(client, app):
    run_id = make(client, app)
    r = client.patch(f"/api/runs/{run_id}/frames", json={"include": {"20260110-S2A": True, "20260120-S2A": False}})
    assert r.json() == {"included": 2}
    frames = {f["id"]: f["include"] for f in client.get(f"/api/runs/{run_id}").json()["frames"]}
    assert frames == {"20260105-S2A": True, "20260110-S2A": True, "20260120-S2A": False}
    assert client.patch("/api/runs/20200101-000000/frames", json={"include": {}}).status_code == 404


def test_exports(client, app):
    run_id = make(client, app)
    r = client.post(f"/api/runs/{run_id}/exports", json={"format": "webp", "size": "720"})
    assert r.status_code == 202
    app.state.jobs.wait(30)
    assert app.state.jobs.current.result["name"] == "union-buildings-2026.webp"

    # browser MP4: the server prepares pictures, the page uploads the finished file
    client.post(f"/api/runs/{run_id}/exports", json={"format": "mp4"})
    app.state.jobs.wait(30)
    pictures = app.state.jobs.current.result["pictures"]
    assert client.get(pictures[0]["url"]).status_code == 200
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100
    assert client.put(f"/api/runs/{run_id}/exports/x.mp4", content=b"not a video at all").status_code == 400
    assert client.put(f"/api/runs/{run_id}/exports/..%2Fx.mp4", content=mp4).status_code in (400, 404)
    assert client.put(f"/api/runs/{run_id}/exports/union-buildings-2026.mp4", content=mp4).status_code == 200

    names = [e["name"] for e in client.get(f"/api/runs/{run_id}").json()["exports"]]
    assert sorted(names) == ["union-buildings-2026.mp4", "union-buildings-2026.webp"]
    r = client.get(f"/files/runs/{run_id}/exports/union-buildings-2026.webp?download=1")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert client.delete(f"/api/runs/{run_id}/exports/union-buildings-2026.webp").status_code == 204
    assert client.delete(f"/api/runs/{run_id}/exports/run.json").status_code == 404
    assert client.post(f"/api/runs/{run_id}/exports", json={"format": "mp4", "encoder": "ffmpeg"}).status_code == 400


def test_pictures_of_a_cancelled_mp4_are_removed(client, app):
    run_id = make(client, app)
    client.post(f"/api/runs/{run_id}/exports", json={"format": "mp4"})
    app.state.jobs.wait(30)
    url = app.state.jobs.current.result["pictures"][0]["url"]
    assert client.get(url).status_code == 200
    assert client.delete(f"/api/runs/{run_id}/pictures").status_code == 204
    assert client.get(url).status_code == 404
    assert client.delete("/api/runs/20200101-000000/pictures").status_code == 404


def test_files_stay_inside_the_run(client, app, tmp_path):
    run_id = make(client, app)
    (tmp_path / "places.json").write_text("[]")
    for path in [f"/files/runs/{run_id}/../../places.json", f"/files/runs/{run_id}/..%2F..%2Fplaces.json",
                 "/files/runs/..%2F/places.json", f"/files/runs/{run_id}/frames/missing.png"]:
        assert client.get(path).status_code == 404, path


def test_delete_run(client, app):
    run_id = make(client, app)
    assert client.delete(f"/api/runs/{run_id}").status_code == 204
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert client.get("/api/runs").json() == []
    assert (app.state.settings.data_dir / "cache").is_dir()  # downloads are kept


def test_runs_left_running_show_as_cancelled(tmp_path):
    store, run = make_run(tmp_path)
    store.write(run["id"], {**run, "status": "running"})
    client = TestClient(create_app(Settings(data_dir=tmp_path)), base_url="http://127.0.0.1:8000")
    assert client.get("/api/runs").json()[0]["status"] == "cancelled"


def test_run_store_helpers(tmp_path):
    store, run = make_run(tmp_path, start=date(2026, 1, 1))
    assert store.file(run["id"], "frames/20260105-S2A.png") is not None
    assert store.file(run["id"], "../../cache") is None
    assert store.set_included(run["id"], {"20260105-S2A": False})["frames"][0]["include"] is False
    assert store.exports(run["id"]) == []
    assert store.delete(run["id"]) and not store.delete(run["id"])
