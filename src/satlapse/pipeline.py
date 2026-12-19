"""A run from start to finish: find passes, download what is missing, check clouds, even out the light, make
frames.

A frame is one pass ("Every clear pass") or a blend of every pass in a month or year.

Shared by the command line and the web app's job runner. It reports progress through a
callback and stops between items when the cancel event is set. Downloaded
passes stay in the cache, so a cancelled or repeated run never downloads them again.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date, datetime

from satlapse import blend, light
from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.clouds import pct, screen
from satlapse.files import replace
from satlapse.models import RunConfig
from satlapse.render import frame_image, thumbnail, view_bands, view_image, view_layers
from satlapse.runs import FOLDERS, RunStore
from satlapse.sources import Pass, Scene, get_source
from satlapse.sources.base import BANDS

log = logging.getLogger(__name__)

WORKERS = 4
ATTEMPTS = 3
BACKOFF = 2.0  # seconds, doubled per retry
HOLD_BYTES = 500_000_000  # blends kept in memory between checking and drawing

GONE = ("Some of the downloaded imagery for this timelapse is no longer on this computer. "
        "Make it again to download it.")


class Cancelled(Exception):
    pass


class RunError(Exception):
    """A run could not be made. The message is shown to the user."""


@dataclass(frozen=True)
class Progress:
    stage: str  # "find", "download", "check", "frames"
    done: int
    total: int
    message: str
    run_id: str | None = None  # set once the run folder exists
    frame: dict | None = None  # each new frame, as it is made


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

        engine = self.catalog.engine(config.source)
        grid = config.area.grid(engine.info.resolution_m)

        report(Progress("find", 0, 0, "Finding passes"))
        found = self.catalog.passes(config.source, config.area, config.start, config.end, config.months)
        if not found:
            raise RunError("No passes found for this box and time span. Try a longer span or all months.")
        passes = found if config.mode == "dates" else blend.select(found, config.mode)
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
            "stats": {"passes": len(found)},
            "frames": [],
        }
        self.store.write(run_id, data)
        note = f"{len(found)} passes found" + (f", using the clearest {len(passes)}" if len(passes) < len(found) else "")
        report(Progress("find", len(found), len(found), note, run_id=run_id))
        try:
            self.cache.prepare(config.source, grid)
            missing = [p for p in passes if not self.cache.has(config.source, grid, p.id)]
            t0 = time.monotonic()
            failed = self._download(engine, grid, missing, len(passes), report, cancel)
            download_seconds = time.monotonic() - t0

            check = self._check_passes if config.mode == "dates" else self._check_blends
            samples: list[light.Sample] = []
            held: dict[str, Scene] = {}
            frames = check(config, engine, grid, passes, failed, samples, held,
                           lambda done, total, kept: report(Progress(
                               "check", done, total, f"{kept} clear so far", run_id=run_id)), cancel)
            if not frames:
                raise RunError("Could not download any imagery. Check your internet connection and try again.")
            kept = sum(f["keep"] for f in frames)
            for i, f in enumerate(self._draw(config, engine.info, grid, frames, samples, folder, cancel, held)):
                report(Progress("frames", i + 1, len(frames), f"{kept} clear", run_id=run_id, frame=f))
            data["frames"] = frames
            data["stats"] = {
                "passes": len(found), "used": len(passes), "cached": len(passes) - len(missing),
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

    def _blend(self, source: str, grid, ids: list[str], qualities: dict | None = None):
        """Bands and quality of a blend of the cached passes `ids` (see blend.combine)."""
        qualities = qualities or {pid: self.cache.load_quality(source, grid, pid) for pid in ids}

        def band(name: str) -> list:
            arrays = [self.cache.load_array(source, grid, pid, name) for pid in ids]
            if any(a is None for a in arrays) or any(qualities[pid] is None for pid in ids):
                raise RunError(GONE)
            return arrays

        return blend.combine([qualities[pid] for pid in ids], band)

    def render(self, run_id: str, view: str | None = None, steady: bool | None = None,
               progress: Callable[[Progress], None] | None = None, cancel: threading.Event | None = None) -> dict:
        """Draw a finished run's frames again in another view, or with steady light on or off, from
        the cached imagery.

        Nothing is downloaded and frame choices are kept. New pictures go to a side folder and
        replace the old ones only once all are made, so a cancelled render changes nothing.
        """
        report = progress or (lambda p: None)
        cancel = cancel or threading.Event()
        data = self.store.read(run_id)
        if data is None:
            raise RunError("That timelapse no longer exists.")
        look = {"view": view or data["config"]["view"],
                "steady": data["config"].get("steady", False) if steady is None else steady}  # not in older runs
        config = RunConfig.model_validate({**data["config"], **look})
        info = get_source(config.source)
        grid = config.area.grid(info.resolution_m)
        folder = self.store.path(run_id)
        side = folder / ".render"
        shutil.rmtree(side, ignore_errors=True)
        for name in FOLDERS:
            (side / name).mkdir(parents=True)
        frames = data["frames"]
        n = len(frames)
        try:
            samples = []
            for i, f in enumerate(frames if config.steady else []):
                if cancel.is_set():
                    raise Cancelled
                scene = self._scene(config.source, grid, f, view_bands(config.view))
                samples.append(self._sample(scene, config, f))
                report(Progress("check", i + 1, n, f"{i + 1} of {n} compared", run_id=run_id))
            for i, f in enumerate(self._draw(config, info, grid, frames, samples, side, cancel)):
                report(Progress("frames", i + 1, n, f"{i + 1} of {n} drawn", run_id=run_id))
            if cancel.is_set():
                raise Cancelled
            (folder / "stamps").mkdir(exist_ok=True)  # not in older runs
            for f in frames:
                for rel in (f["image"], f["thumb"], f["stamp"]):
                    replace(side / rel, folder / rel)
            with self.store.lock:  # frame choices may have changed meanwhile: change only the look
                data = self.store.read(run_id)
                data["config"].update(look)
                for f, drawn in zip(data["frames"], frames, strict=True):
                    f["stamp"] = drawn["stamp"]
                self.store.write(run_id, data)
        finally:
            shutil.rmtree(side, ignore_errors=True)
        return data

    def _scene(self, source: str, grid, f: dict, bands: tuple[str, ...] = BANDS) -> Scene:
        """The imagery of a frame, from the cache: its pass, or its blend."""
        if "blended" in f:
            values, quality = self._blend(source, grid, f["blended"])
            return Scene(pass_id=f["id"], acquired=datetime.fromisoformat(f["date"]), platform=f["platform"],
                         scene_cloud=f["scene_cloud"], bands=values, quality=quality)
        scene = self.cache.load(source, grid, f["id"], bands)
        if scene is None:
            raise RunError(GONE)
        return scene

    @staticmethod
    def _sample(scene: Scene, config: RunConfig, f: dict) -> light.Sample:
        return light.sample(view_layers(scene, config.view), scene.quality, date.fromisoformat(f["date"]))

    def _draw(self, config, info, grid, frames: list[dict], samples: list[light.Sample], folder, cancel,
              held: dict[str, Scene] | None = None) -> Iterator[dict]:
        """Make the pictures of checked frames, one by one, adding their files to each frame's record.
        With steady light, `samples` holds a small copy of every frame."""
        held = held or {}
        fits = [None] * len(frames)
        if config.steady:
            fits = light.match(samples, [f["keep"] for f in frames],
                               None if config.mode == "yearly" else light.MAX_DAYS)
        for f, fit in zip(frames, fits, strict=True):
            if cancel.is_set():
                raise Cancelled
            scene = held.pop(f["id"], None) or self._scene(config.source, grid, f)
            img, strip = frame_image(view_image(scene, config.view, fit), f["label"], info.credit(int(f["date"][:4])),
                                     config.view)
            key = f["id"]
            f.update(image=f"frames/{key}.png", thumb=f"thumbs/{key}.webp", stamp=f"stamps/{key}.png")
            img.save(folder / f["image"])
            strip.save(folder / f["stamp"])
            thumbnail(img).save(folder / f["thumb"], quality=82)
            yield f

    def _check_passes(self, config, engine, grid, passes, failed, samples, held, report, cancel) -> list[dict]:
        """One frame per pass, with its verdict but no picture yet. Adds each one's sample to `samples`."""
        frames: list[dict] = []
        kept = 0
        gap_reason = getattr(engine, "gap_reason", lambda p: None)
        for i, p in enumerate(passes):
            if cancel.is_set():
                raise Cancelled
            if p.id in failed:
                continue
            scene = self.cache.load(config.source, grid, p.id, view_bands(config.view) if config.steady else ())
            if scene is None:
                failed[p.id] = "The downloaded file could not be read"
                continue
            verdict = screen(scene.quality, config.strict).to_json()
            if verdict["why"] == "gaps" and (why := gap_reason(p)):
                verdict["reason"] = why
            day = p.date.isoformat()
            kept += verdict["keep"]
            frames.append({"id": p.id, "date": day, "label": day, "platform": p.platform,
                           "scene_cloud": p.scene_cloud, "include": verdict["keep"], **verdict})
            if config.steady:
                samples.append(self._sample(scene, config, frames[-1]))
            report(i + 1, len(passes), kept)
        mark_same_day(frames)
        return frames

    def _check_blends(self, config, engine, grid, passes, failed, samples, held, report, cancel) -> list[dict]:
        """One frame per month or year, blended from the clearest passes in it, with its verdict but no
        picture yet. Blends are slow to make, so as many as fit in HOLD_BYTES are kept in `held`."""
        groups = blend.group([p for p in passes if p.id not in failed], config.mode)
        frames: list[dict] = []
        kept = room = 0
        for i, (period, group) in enumerate(groups):
            if cancel.is_set():
                raise Cancelled
            qualities = {p.id: q for p in group
                         if (q := self.cache.load_quality(config.source, grid, p.id)) is not None}
            chosen = blend.pick(qualities)
            if not chosen:
                continue
            used = [p for p in group if p.id in chosen]
            bands, quality = self._blend(config.source, grid, chosen, qualities)
            scene = Scene(pass_id=period.key, acquired=min(p.acquired for p in used), platform=blend.platforms(used),
                          scene_cloud=round(sum(p.scene_cloud for p in used) / len(used), 2),
                          bands=bands, quality=quality)
            del qualities
            verdict = screen(scene.quality, config.strict).to_json()
            n = len(chosen)
            passes_word = f"{n} pass{'' if n == 1 else 'es'}"
            if verdict["keep"]:
                verdict["reason"] = f"Blend of {passes_word}" + (f" ({pct(verdict['bad'])} cloud left)"
                                                                 if verdict["bad"] >= 0.005 else "")
            else:
                verdict["reason"] = f"{verdict['reason']}, even blending {passes_word}"
            kept += verdict["keep"]
            frames.append({"id": period.key, "date": period.first.isoformat(), "label": period.label,
                           "platform": scene.platform, "scene_cloud": scene.scene_cloud, "passes": len(group),
                           "blended": chosen, "include": verdict["keep"], **verdict})
            if config.steady:
                samples.append(self._sample(scene, config, frames[-1]))
            room += quality.nbytes + sum(a.nbytes for a in bands.values())
            if room <= HOLD_BYTES:
                held[period.key] = scene
            report(i + 1, len(groups), kept)
        return frames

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
