"""The local web app: page, static files and JSON API. Served on 127.0.0.1 only."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator, model_validator

from satlapse import __version__
from satlapse.area import MAX_LAT, MAX_SIDE_KM, MIN_LAT, MIN_SIDE_KM
from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.files import replace
from satlapse.geocode import BadCoordinates, GeocodeError, Geocoder
from satlapse.jobs import Busy, JobRunner
from satlapse.models import DEFAULT_PLACE, ExportConfig, RunConfig, readable_errors
from satlapse.places import Place, PlaceStore
from satlapse.runs import EXPORT_NAME, RunStore
from satlapse.settings import SATELLITE_ATTRIBUTION, Settings
from satlapse.sources import SOURCES, NotAvailable, SearchError
from satlapse.views import VIEWS

STATIC = Path(__file__).parent / "static"

MODES = {
    "dates": {"name": "Every clear pass", "summary": "One frame for each cloud-free day. The most frames."},
    "monthly": {"name": "One per month", "summary": "Blends each month's clear pixels into one cloud-free picture."},
    "yearly": {"name": "One per year", "summary": "Blends a year (or season) into one picture. Best for long-term change."},
}


MAX_UPLOAD = 4 * 1024**3  # a browser-made MP4
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
SSE_PING = 15.0  # seconds between keep-alive comments
BUSY = "A timelapse is already being made. Wait for it to finish, or cancel it."


class FrameChoice(BaseModel):
    include: dict[str, bool]


class LookChoice(BaseModel):
    """How a finished run should look: another view, or steady light on or off."""

    view: str | None = None
    steady: bool | None = None

    @field_validator("view")
    @classmethod
    def _known(cls, v: str | None) -> str | None:
        if v is not None and v not in VIEWS:
            raise ValueError(f"Unknown view {v!r}. Choose one of: {', '.join(VIEWS)}.")
        return v

    @model_validator(mode="after")
    def _something(self) -> LookChoice:
        if self.view is None and self.steady is None:
            raise ValueError("Choose a view, or steady light on or off.")
        return self


def _refusal(request: Request) -> str | None:
    """Why a request is not from satlapse's own page, or None if it is.

    The app has no login, so other websites open in the same browser must not be able to use it.
    Checking Host stops a site that points its own name at 127.0.0.1 (DNS rebinding); checking
    Origin stops a site that posts to this address.
    """
    host = request.headers.get("host", "")
    if urlsplit(f"//{host}").hostname not in LOCAL_HOSTS:
        return "satlapse only answers on this computer, at 127.0.0.1 or localhost."
    origin = request.headers.get("origin")
    if origin and request.method not in ("GET", "HEAD", "OPTIONS") and urlsplit(origin).netloc != host:
        return "This request came from another website."
    return None


def _readable(exc: RequestValidationError) -> str:
    return readable_errors(exc.errors())


def _error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


def summary(run: dict, jobs: JobRunner) -> dict:
    """A run for the History list."""
    frames = run.get("frames", [])
    chosen = [f for f in frames if f.get("include")]
    first = chosen[0] if chosen else (frames[0] if frames else None)
    status = run.get("status", "failed")
    live = jobs.current
    if status == "running" and not (live and not live.finished and live.run_id == run["id"]):
        status = "cancelled"  # the app was closed while it ran
    c = run.get("config", {})
    return {
        "id": run["id"], "created": run.get("created"), "status": status, "title": run.get("title", ""),
        "source": run.get("source", {}).get("name", ""), "start": c.get("start"), "end": c.get("end"),
        "months": c.get("months", []), "mode": c.get("mode"), "aspect": c.get("area", {}).get("aspect", "16:9"),
        "frames": len(frames), "included": len(chosen), "error": run.get("error"),
        "thumb": f"/files/runs/{run['id']}/{first['thumb']}" if first else None,
    }


def create_app(settings: Settings | None = None, geocoder: Geocoder | None = None,
               catalog: Catalog | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    places = PlaceStore(settings.places_file)
    geo = geocoder or Geocoder(settings.nominatim_url)
    catalog = catalog or Catalog()
    cache = SceneCache(settings.data_dir / "cache")
    store = RunStore(settings.data_dir / "runs")
    jobs = JobRunner()
    ffmpeg = settings.ffmpeg

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        if jobs.cancel():  # closing the app stops a running job; downloads so far stay cached
            jobs.wait(10)

    app = FastAPI(title="satlapse", version=__version__, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.settings = settings
    app.state.jobs = jobs
    app.state.store = store

    @app.middleware("http")
    async def guard_and_no_cache(request: Request, call_next):
        if why := _refusal(request):
            return _error(why, 403)
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith("/static/"):
            # Browsers otherwise keep old scripts after an upgrade.
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": _readable(exc)}, status_code=400)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", media_type="text/html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/api/config")
    def config() -> dict:
        return {
            "version": __version__,
            "today": date.today().isoformat(),
            "defaults": DEFAULT_PLACE,
            "limits": {"max_side_km": MAX_SIDE_KM, "min_side_km": MIN_SIDE_KM, "min_lat": MIN_LAT, "max_lat": MAX_LAT},
            "sources": [s.to_json() for s in SOURCES.values()],
            "modes": [{"key": k, **v} for k, v in MODES.items()],
            "views": [v.to_json() for v in VIEWS.values()],
            "map": {
                "style": settings.street_style_url,
                "satellite": {"tiles": settings.satellite_tiles_url, "attribution": SATELLITE_ATTRIBUTION, "maxzoom": 14},
            },
            "features": {"imagery": True, "estimate": True, "ffmpeg": bool(ffmpeg)},
        }

    @app.get("/api/places")
    def get_places() -> list[Place]:
        return places.load()

    @app.put("/api/places")
    def put_places(items: list[Place]) -> list[Place]:
        try:
            return places.save(items)
        except ValueError as e:
            return JSONResponse({"detail": str(e)}, status_code=400)

    @app.get("/api/geocode")
    def geocode(q: str = Query(min_length=1, max_length=200), lang: str = Query(default="en", pattern="^[a-z]{2}$")):
        try:
            return {"results": geo.search(q, lang), "attribution": "Search by Nominatim, © OpenStreetMap contributors"}
        except GeocodeError as e:
            return _error(str(e), 400 if isinstance(e, BadCoordinates) else 502)

    @app.post("/api/estimate")
    def preview(run: RunConfig):
        """Passes, likely frames, download size and time, before anything is downloaded."""
        from satlapse.estimate import estimate

        try:
            return estimate(run, catalog, cache)
        except SearchError as e:
            return JSONResponse({"detail": str(e)}, status_code=502)

    # ------------------------------------------------------------ runs

    def pipeline():
        from satlapse.pipeline import Pipeline

        return Pipeline(catalog, cache, store)

    @app.post("/api/runs", status_code=202)
    def start_run(run: RunConfig):
        from satlapse.jobs import run_work

        try:
            catalog.engine(run.source)
        except NotAvailable as e:
            return _error(str(e), 400)
        try:
            job = jobs.start("run", run.title, run_work(pipeline(), run))
        except Busy:
            return _error(BUSY, 409)
        return job.snapshot()

    @app.get("/api/runs")
    def list_runs() -> list[dict]:
        return [summary(r, jobs) for i in store.ids() if (r := store.read(i))]

    def load_run(run_id: str) -> dict | None:
        try:
            return store.read(run_id)
        except ValueError:
            return None

    def running(run_id: str) -> bool:
        live = jobs.current
        return bool(live and not live.finished and live.run_id == run_id)

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        run = load_run(run_id)
        if run is None:
            return _error("This run no longer exists.", 404)
        source = SOURCES.get(run.get("config", {}).get("source"))
        years = sorted({f["date"][:4] for f in run.get("frames", [])})
        credits = {y: source.credit(int(y)) for y in years} if source else {}
        return {**run, "status": summary(run, jobs)["status"], "exports": store.exports(run_id), "credits": credits}

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str):
        if load_run(run_id) is None:
            return _error("This run no longer exists.", 404)
        if jobs.busy() and jobs.current.run_id == run_id:  # being made, or being exported
            return _error("This run is busy. Wait for it to finish, or cancel it.", 409)
        store.delete(run_id)
        return Response(status_code=204)

    @app.patch("/api/runs/{run_id}/frames")
    def choose_frames(run_id: str, choice: FrameChoice):
        if running(run_id):
            return _error("Wait for the frames to finish before changing them.", 409)
        if load_run(run_id) is None:
            return _error("This run no longer exists.", 404)
        run = store.set_included(run_id, choice.include)
        return {"included": sum(f["include"] for f in run["frames"])}

    # ------------------------------------------------------------ exports

    @app.post("/api/runs/{run_id}/render", status_code=202)
    def start_render(run_id: str, choice: LookChoice):
        """Draw a finished run again in another view, or with steady light on or off: a short job
        over the cached imagery."""
        from satlapse.jobs import render_work

        run = load_run(run_id)
        if run is None:
            return _error("This run no longer exists.", 404)
        if run.get("status") != "done":
            return _error("Only a finished timelapse can be drawn again.", 409)
        what = VIEWS[choice.view].name if choice.view else f"steady light {'on' if choice.steady else 'off'}"
        try:
            job = jobs.start("render", f"{run['title']} ({what})",
                             render_work(pipeline(), run_id, choice.view, choice.steady), run_id=run_id)
        except Busy:
            return _error(BUSY, 409)
        return job.snapshot()

    @app.post("/api/runs/{run_id}/exports", status_code=202)
    def start_export(run_id: str, config: ExportConfig):
        from satlapse.jobs import export_work

        run = load_run(run_id)
        if run is None:
            return _error("This run no longer exists.", 404)
        if run.get("status") != "done":
            return _error("This run has no finished frames to export.", 409)
        if config.format == "mp4" and config.encoder == "ffmpeg" and not ffmpeg:
            return _error("FFmpeg was not found. Install it, or make the MP4 in the browser.", 400)
        try:
            job = jobs.start("export", f"{run['title']} ({config.format.upper()})",
                             export_work(store, run_id, config, ffmpeg), run_id=run_id)
        except Busy:
            return _error(BUSY, 409)
        return job.snapshot()

    @app.put("/api/runs/{run_id}/exports/{name}")
    async def upload_export(run_id: str, name: str, request: Request):
        """The browser hands over the MP4 it encoded."""
        if load_run(run_id) is None:
            return _error("This run no longer exists.", 404)
        if not (EXPORT_NAME.match(name) and name.endswith(".mp4")):
            return _error("Not an MP4 export name.", 400)
        folder = store.path(run_id) / "exports"
        folder.mkdir(exist_ok=True)
        tmp = folder / (name[:-4] + ".part.mp4")
        size = 0
        with tmp.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    return _error("That video is too big.", 413)
                out.write(chunk)
        with tmp.open("rb") as f:
            head = f.read(12)
        if len(head) < 12 or head[4:8] != b"ftyp":
            tmp.unlink(missing_ok=True)
            return _error("That is not an MP4 file.", 400)
        replace(tmp, folder / name)
        shutil.rmtree(folder / ".mp4", ignore_errors=True)
        return {"exports": store.exports(run_id)}

    @app.delete("/api/runs/{run_id}/pictures", status_code=204)
    def drop_pictures(run_id: str):
        """The browser gave up on an MP4: remove the pictures made for it."""
        if load_run(run_id) is None:
            return _error("This run no longer exists.", 404)
        if running(run_id):
            return _error(BUSY, 409)  # they may belong to the export being made now
        shutil.rmtree(store.path(run_id) / "exports" / ".mp4", ignore_errors=True)
        return Response(status_code=204)

    @app.delete("/api/runs/{run_id}/exports/{name}", status_code=204)
    def delete_export(run_id: str, name: str):
        if load_run(run_id) is None or not EXPORT_NAME.match(name):
            return _error("No such export.", 404)
        path = store.path(run_id) / "exports" / name
        if not path.is_file():
            return _error("No such export.", 404)
        path.unlink()
        return Response(status_code=204)

    @app.get("/files/runs/{run_id}/{rel:path}", include_in_schema=False)
    def run_file(run_id: str, rel: str, download: bool = False):
        try:
            path = store.file(run_id, rel)
        except ValueError:
            path = None
        if path is None:
            return _error("Not found.", 404)
        headers = {"Cache-Control": "no-cache"}
        if download:
            return FileResponse(path, filename=path.name, headers=headers)
        return FileResponse(path, headers=headers)

    # ------------------------------------------------------------ jobs

    @app.get("/api/jobs/current")
    def current_job():
        job = jobs.current
        return job.snapshot() if job else {"status": "idle"}

    @app.post("/api/jobs/current/cancel")
    def cancel_job():
        return {"cancelled": jobs.cancel()}

    @app.get("/api/jobs/current/events", include_in_schema=False)
    async def job_events(request: Request):
        """Server-Sent Events: a snapshot whenever the job changes, ending when it ends."""
        job = jobs.current
        if job is None:
            return Response(status_code=204)  # tells the browser not to reconnect

        async def stream():
            sent, cursor, quiet = -1, 0, time.monotonic()
            while True:
                if job.version != sent:
                    snap = job.snapshot(since=cursor)
                    sent, cursor = snap["version"], snap["frame_count"]
                    yield f"data: {json.dumps(snap)}\n\n"
                    quiet = time.monotonic()
                    if snap["status"] != "running":
                        return
                elif time.monotonic() - quiet > SSE_PING:
                    yield ": ping\n\n"
                    quiet = time.monotonic()
                if await request.is_disconnected():
                    return
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app
