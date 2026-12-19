"""Command line.

    satlapse                 start the local web app and open it in your browser
    satlapse estimate ...    preview a timelapse: passes, likely frames, download size
    satlapse run ...         download imagery and make the frames
"""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import webbrowser
from datetime import date, timedelta

from pydantic import ValidationError

from satlapse import __version__
from satlapse.settings import Settings


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((host, port)) != 0


def _add_area_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("place (default: the app's default place, Union Buildings, Pretoria)")
    g.add_argument("--place", metavar="NAME", help="a saved place, by name")
    g.add_argument("--lat", type=float, help="centre latitude")
    g.add_argument("--lon", type=float, help="centre longitude")
    g.add_argument("--width", type=float, metavar="KM", help="box width in km")
    g.add_argument("--aspect", choices=["16:9", "1:1", "9:16"], help="video shape")
    g = p.add_argument_group("imagery")
    g.add_argument("--source", choices=["sentinel-2", "landsat"], help="satellite (default sentinel-2)")
    g.add_argument("--start", type=date.fromisoformat, metavar="YYYY-MM-DD", help="first day (default: a year ago)")
    g.add_argument("--end", type=date.fromisoformat, metavar="YYYY-MM-DD", help="last day (default: today)")
    g.add_argument("--months", metavar="M,M,...", help="season, e.g. 6,7,8 for June to August (default: all year)")
    g.add_argument("--frames", choices=["dates", "monthly", "yearly"],
                   help="every clear pass, or one blend per month or year (default: dates for Sentinel-2, yearly for Landsat)")
    g.add_argument("--strict", choices=["relaxed", "balanced", "strict"], default="balanced", help="cloud check")
    g.add_argument("--view", choices=["natural", "infrared", "plants", "water", "builtup"],
                   help="how the frames are coloured (default natural)")
    g.add_argument("--no-steady", action="store_true",
                   help="keep the light as the satellites saw it, with its flicker")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="satlapse", description="Make satellite timelapses of any place, in a local web app.")
    p.add_argument("--version", action="version", version=f"satlapse {__version__}")
    sub = p.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="start the web app (the default)")
    for parser in (p, serve):
        parser.add_argument("--port", type=int, help="port to listen on (default 8000, or SATLAPSE_PORT)")
        parser.add_argument("--no-browser", action="store_true", help="don't open the browser")
    est = sub.add_parser("estimate", help="preview passes, likely frames and download size")
    run = sub.add_parser("run", help="download imagery and make the frames")
    for parser in (est, run):
        _add_area_args(parser)
    for parser in (p, serve, est, run):
        parser.add_argument("-v", "--verbose", action="store_true", help="more logging")
    return p


def _not_a_hang_up(record: logging.LogRecord) -> bool:
    """False for asyncio's traceback when the browser drops a connection, e.g. on a page reload (Windows)."""
    return not (record.exc_info and isinstance(record.exc_info[1], ConnectionResetError))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    if not args.verbose:  # GDAL remarks on Landsat's "fill" value for every image; it is expected
        logging.getLogger("rasterio._err").setLevel(logging.ERROR)
        logging.getLogger("asyncio").addFilter(_not_a_hang_up)
    try:
        settings = Settings.from_env()
        if getattr(args, "port", None):
            settings = Settings.from_env(port=args.port)
    except ValueError as e:
        print(f"satlapse: {e}")
        return 2
    if args.command in ("estimate", "run"):
        return imagery_command(args, settings)
    return serve(settings, open_browser=not args.no_browser)


def serve(settings: Settings, open_browser: bool = True) -> int:
    import uvicorn

    from satlapse.web.app import create_app

    if not _port_free(settings.host, settings.port):
        print(f"satlapse: port {settings.port} is already in use. Is satlapse already running? "
              f"Otherwise try: satlapse --port {settings.port + 1}")
        return 1
    url = f"http://{settings.host}:{settings.port}/"
    print(f"satlapse {__version__} running at {url}  (data: {settings.data_dir})  Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")
    return 0


def build_config(args: argparse.Namespace, settings: Settings):
    """RunConfig from a saved place (or the default place) plus command-line overrides."""
    from satlapse.models import DEFAULT_PLACE, RunConfig
    from satlapse.places import PlaceStore

    base = {k: v for k, v in DEFAULT_PLACE.items()}
    base["area"] = dict(DEFAULT_PLACE["area"])
    if args.place:
        wanted = args.place.strip().lower()
        found = [p for p in PlaceStore(settings.places_file).load() if p.name.lower() == wanted]
        if not found:
            raise ValueError(f"No saved place called {args.place!r}. Star it in the app first, "
                             "or give --lat, --lon and --width.")
        p = found[0]
        base = {"name": p.name, "area": p.area.model_dump(), "source": p.source, "mode": p.mode, "view": p.view}
    if args.lat is not None or args.lon is not None:
        base["name"] = ""
    for key, value in (("lat", args.lat), ("lon", args.lon), ("width_km", args.width), ("aspect", args.aspect)):
        if value is not None:
            base["area"][key] = value
    if args.source and args.source != base["source"]:
        from satlapse.sources import get_source

        base["source"] = args.source
        base["mode"] = get_source(args.source).default_mode
    if args.frames:
        base["mode"] = args.frames
    if args.view:
        base["view"] = args.view
    end = args.end or date.today()
    months = [int(m) for m in args.months.split(",") if m.strip()] if args.months else []
    return RunConfig(**base, start=args.start or end - timedelta(days=365), end=end, months=months,
                     strict=args.strict, steady=not args.no_steady)


def _duration(seconds: float) -> str:
    return "under a minute" if seconds < 60 else f"about {round(seconds / 60)} min"


def imagery_command(args: argparse.Namespace, settings: Settings) -> int:
    from satlapse.models import readable_errors
    from satlapse.sources import NotAvailable, SearchError

    try:
        config = build_config(args, settings)
    except ValidationError as e:
        print(f"satlapse: {readable_errors(e.errors())}")
        return 2
    except ValueError as e:
        print(f"satlapse: {e}")
        return 2

    from satlapse.cache import SceneCache
    from satlapse.catalog import Catalog
    from satlapse.runs import RunStore

    catalog = Catalog()
    cache = SceneCache(settings.data_dir / "cache")
    months = f", months {','.join(map(str, config.months))}" if config.months else ""
    frames = {"dates": "every clear pass", "monthly": "one per month", "yearly": "one per year"}[config.mode]
    print(f"{config.title}: {config.area.width_km:g} km wide, {config.area.aspect}, {config.source}, "
          f"{config.start} to {config.end}{months}, {frames}")
    try:
        if args.command == "estimate":
            return _print_estimate(config, catalog, cache)
        return _run(config, catalog, cache, RunStore(settings.data_dir / "runs"))
    except (SearchError, NotAvailable) as e:
        print(f"satlapse: {e}")
        return 1


def _print_estimate(config, catalog, cache) -> int:
    from satlapse.estimate import estimate

    e = estimate(config, catalog, cache)
    if e["passes"]:
        print(f"  {e['passes']} passes ({e['cached']} already downloaded), about {e['expected']} {e['unit']}")
        print(f"  download about {e['download_mb']:g} MB, {_duration(e['seconds'])}")
    for m in e["messages"]:
        print(f"  {'Note' if m['kind'] == 'info' else 'Warning' if m['kind'] == 'warn' else 'Problem'}: {m['text']}")
    return 0 if e["passes"] else 1


def _run(config, catalog, cache, store) -> int:
    from satlapse.pipeline import Cancelled, Pipeline, Progress, RunError

    last = {"stage": None}

    def show(p: Progress) -> None:
        if p.stage == "find":
            print("  Finding passes...")
        elif p.stage == "download":
            if last["stage"] != "download":
                print(f"  Downloading {p.total} passes ({p.message})")
            elif p.done == p.total or p.done % 10 == 0:
                print(f"    {p.done}/{p.total}")
        elif p.stage in ("check", "frames") and (p.done == p.total or last["stage"] != p.stage):
            if p.stage == "check":
                what = "Checking clouds" if config.mode == "dates" else "Blending and checking clouds"
            else:
                what = "Evening out the light and making frames" if config.steady else "Making frames"
            print(f"  {what}... {p.done}/{p.total}, {p.message}")
        last["stage"] = p.stage
        sys.stdout.flush()

    try:
        data = Pipeline(catalog, cache, store).run(config, progress=show)
    except KeyboardInterrupt:
        print("Stopped. Downloaded passes are kept and will not be downloaded again.")
        return 130
    except (RunError, Cancelled) as e:
        print(f"satlapse: {e}")
        return 1
    s = data["stats"]
    unit = {"dates": "frames", "monthly": "months", "yearly": "years"}[config.mode]
    used = f", using the clearest {s['used']}" if s["used"] < s["passes"] else ""
    print(f"Done in {s['seconds']:g} s: {s['kept']} clear {unit}, {s['dropped']} left out "
          f"(from {s['passes']} passes{used}; {s['cached']} were already downloaded).")
    for pass_id, why in s["failed"].items():
        print(f"  Could not download {pass_id}: {why}")
    print(f"Frames: {store.path(data['id']) / 'frames'}")
    return 0
