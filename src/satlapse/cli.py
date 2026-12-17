"""Command line: `satlapse` starts the local web app and opens it in your browser."""

from __future__ import annotations

import argparse
import logging
import socket
import threading
import webbrowser

from satlapse import __version__
from satlapse.settings import Settings


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((host, port)) != 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="satlapse", description="Make satellite timelapses of any place, in a local web app.")
    p.add_argument("--version", action="version", version=f"satlapse {__version__}")
    sub = p.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="start the web app (the default)")
    for parser in (p, serve):
        parser.add_argument("--port", type=int, help="port to listen on (default 8000, or SATLAPSE_PORT)")
        parser.add_argument("--no-browser", action="store_true", help="don't open the browser")
        parser.add_argument("-v", "--verbose", action="store_true", help="more logging")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
    except ValueError as e:
        print(f"satlapse: {e}")
        return 2
    if args.port:
        settings = Settings.from_env(port=args.port)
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
