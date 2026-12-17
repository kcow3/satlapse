"""The local web app: page, static files and JSON API. Served on 127.0.0.1 only."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from satlapse import __version__
from satlapse.area import MAX_LAT, MAX_SIDE_KM, MIN_LAT, MIN_SIDE_KM
from satlapse.geocode import GeocodeError, Geocoder
from satlapse.places import Place, PlaceStore
from satlapse.settings import SATELLITE_ATTRIBUTION, Settings
from satlapse.sources import SOURCES
from satlapse.views import VIEWS

STATIC = Path(__file__).parent / "static"

DEFAULT_PLACE = {
    "name": "Union Buildings, Pretoria",
    "area": {"lat": -25.74, "lon": 28.2119, "width_km": 3.0, "aspect": "16:9"},
    "source": "sentinel-2",
    "mode": "dates",
    "view": "natural",
}

MODES = {
    "dates": {"name": "Every clear pass", "summary": "One frame for each cloud-free day. The most frames."},
    "monthly": {"name": "One per month", "summary": "Blends each month's clear pixels into one cloud-free picture."},
    "yearly": {"name": "One per year", "summary": "Blends a year (or season) into one picture. Best for long-term change."},
}


def _readable(exc: RequestValidationError) -> str:
    msgs = []
    for err in exc.errors():
        msg = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
        loc = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query"))
        msgs.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(msgs) or "Invalid request."


def create_app(settings: Settings | None = None, geocoder: Geocoder | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    places = PlaceStore(settings.places_file)
    geo = geocoder or Geocoder(settings.nominatim_url)

    app = FastAPI(title="satlapse", version=__version__, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.settings = settings

    @app.middleware("http")
    async def no_cache_for_page(request: Request, call_next):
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
            "features": {"imagery": False},  # turned on when satellite runs arrive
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
    def geocode(q: str = Query(min_length=1, max_length=200)):
        try:
            return {"results": geo.search(q), "attribution": "Search by Nominatim, © OpenStreetMap contributors"}
        except GeocodeError as e:
            return JSONResponse({"detail": str(e)}, status_code=502)

    return app
