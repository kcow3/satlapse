"""A run from start to finish: find passes, download what is missing, check clouds, make frames.

Shared by the command line and the web app's job runner. It reports progress through a
callback and stops between items when the cancel event is set. Downloaded
passes stay in the cache, so a cancelled or repeated run never downloads them again.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime

from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.clouds import screen
from satlapse.models import RunConfig
from satlapse.render import frame_image, natural, thumbnail
from satlapse.runs import RunStore
from satlapse.sources import NotAvailable, Pass
from satlapse.views import VIEWS

log = logging.getLogger(__name__)

WORKERS = 4
ATTEMPTS = 3
BACKOFF = 2.0  # seconds, doubled per retry

# What the engine can make so far; the rest arrives in later milestones.
RUNNABLE_MODES = {"dates"}
RUNNABLE_VIEWS = {"natural"}


class Cancelled(Exception):
    pass


class RunError(Exception):
    """A run could not be made. The message is shown to the user."""


@dataclass(frozen=True)
class Progress:
    stage: str  # "find", "download", "frames"
    done: int
    total: int
    message: str
    run_id: str | None = None  # set once the run folder exists
    frame: dict | None = None  # each new frame, as it is made


def check_runnable(config: RunConfig) -> None:
    if config.mode not in RUNNABLE_MODES:
        raise NotAvailable("Monthly and yearly blends arrive in a later update. Use \"Every clear pass\" for now.")
    if config.view not in RUNNABLE_VIEWS:
        raise NotAvailable(f"The {VIEWS[config.view].name} view arrives in a later update. "
                           "Use Natural colour for now.")


def mark_same_day(frames: list[dict]) -> None:
    """Two satellites sometimes pass on the same day. Keep the clearer frame of the two."""
    by_date: dict[str, list[dict]] = {}
    for f in frames:
        by_date.setdefault(f["date"], []).append(f)
    for group in by_date.values():
        if len(group) < 2:
            continue
        best = min(group, key=lambda f: (not f["keep"], f["bad"], -f["coverage"]))
        for f in group:
            if f is not best and f["keep"]:
                f["keep"] = f["include"] = False
                f["reason"] = f"Same day as a clearer pass ({best['platform']})"
                f["why"] = "same-day"


class Pipeline:
    def __init__(self, catalog: Catalog, cache: SceneCache, store: RunStore, sleep: Callable[[float], None] = time.sleep):
        self.catalog = catalog
        self.cache = cache
        self.store = store
        self.sleep = sleep

    def run(self, config: RunConfig, progress: Callable[[Progress], None] | None = None,
            cancel: threading.Event | None = None) -> dict:
        report = progress or (lambda p: None)
        cancel = cancel or threading.Event()
        started = time.monotonic()

        check_runnable(config)
        engine = self.catalog.engine(config.source)
        grid = config.area.grid(engine.info.resolution_m)

        report(Progress("find", 0, 0, "Finding passes"))
        passes = self.catalog.passes(config.source, config.area, config.start, config.end, config.months)
        if not passes:
            raise RunError("No passes found for this box and time span. Try a longer span or all months.")
        if cancel.is_set():
            raise Cancelled

        run_id, folder = self.store.create()
        data = {
            "id": run_id,
            "created": datetime.now().astimezone().isoformat(timespec="seconds"),
            "status": "running",
            "title": config.title,
            "config": config.model_dump(mode="json"),
            "source": {"key": engine.info.key, "name": engine.info.name, "resolution_m": engine.info.resolution_m},
            "grid": {"epsg": grid.epsg, "width": grid.width, "height": grid.height, "id": grid.id},
            "stats": {"passes": len(passes)},
            "frames": [],
        }
        self.store.write(run_id, data)
        report(Progress("find", len(passes), len(passes), f"{len(passes)} passes found", run_id=run_id))
        try:
            self.cache.prepare(config.source, grid)
            missing = [p for p in passes if not self.cache.has(config.source, grid, p.id)]
            t0 = time.monotonic()
            failed = self._download(engine, grid, missing, len(passes), report, cancel)
            download_seconds = time.monotonic() - t0

            frames: list[dict] = []
            kept = 0
            for i, p in enumerate(passes):
                if cancel.is_set():
                    raise Cancelled
                if p.id in failed:
                    continue
                scene = self.cache.load(config.source, grid, p.id)
                if scene is None:
                    failed[p.id] = "The downloaded file could not be read"
                    continue
                verdict = screen(scene.quality, config.strict)
                label = p.date.isoformat()
                img = frame_image(natural(scene), label, engine.info.credit(p.date.year))
                img.save(folder / "frames" / f"{p.id}.png")
                thumbnail(img).save(folder / "thumbs" / f"{p.id}.webp", quality=82)
                kept += verdict.keep
                frame = {
                    "id": p.id, "date": label, "label": label, "platform": p.platform,
                    "scene_cloud": p.scene_cloud, "include": verdict.keep, **verdict.to_json(),
                    "image": f"frames/{p.id}.png", "thumb": f"thumbs/{p.id}.webp",
                }
                frames.append(frame)
                report(Progress("frames", i + 1, len(passes), f"{kept} clear so far", run_id=run_id, frame=frame))

            if not frames:
                raise RunError("Could not download any imagery. Check your internet connection and try again.")
            mark_same_day(frames)
            kept = sum(f["keep"] for f in frames)
            data["frames"] = frames
            data["stats"] = {
                "passes": len(passes), "cached": len(passes) - len(missing),
                "downloaded": len(missing) - len(failed), "failed": failed,
                "kept": kept, "dropped": len(frames) - kept,
                "download_seconds": round(download_seconds, 1),
                "seconds": round(time.monotonic() - started, 1),
            }
            data["status"] = "done"
        except Cancelled:
            data["status"] = "cancelled"
            raise
        except Exception as e:
            data["status"] = "failed"
            data["error"] = str(e) if isinstance(e, RunError) else f"Something went wrong: {e}"
            raise
        finally:
            self.store.write(run_id, data)
        return data

    def _download(self, engine, grid, missing: list[Pass], total: int,
                  report: Callable[[Progress], None], cancel: threading.Event) -> dict[str, str]:
        """Fetch missing passes in parallel. Returns {pass id: reason} for passes that failed."""
        failed: dict[str, str] = {}
        if not missing:
            return failed
        source = engine.info.key
        done = 0
        report(Progress("download", 0, len(missing), f"{total - len(missing)} already downloaded"))

        def fetch(p: Pass) -> None:
            for attempt in range(ATTEMPTS):
                if cancel.is_set():
                    return
                try:
                    self.cache.save(source, grid, engine.load(p, grid))
                    return
                except Exception as e:  # noqa: BLE001 - network errors of every kind are retried
                    if attempt == ATTEMPTS - 1:
                        raise
                    log.info("Retrying %s after: %s", p.id, e)
                    self.sleep(BACKOFF * 2**attempt)

        pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="download")
        try:
            pending = {pool.submit(fetch, p): p for p in missing}
            while pending:
                finished, _ = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                if cancel.is_set():
                    raise Cancelled
                for fut in finished:
                    p = pending.pop(fut)
                    if (err := fut.exception()) is not None:
                        log.warning("Could not download %s: %s", p.id, err)
                        failed[p.id] = f"Download failed: {err}"
                    done += 1
                    report(Progress("download", done, len(missing), p.date.isoformat()))
        finally:
            pool.shutdown(wait=not cancel.is_set(), cancel_futures=True)
        return failed
