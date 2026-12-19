"""Background jobs for the web app: one at a time, with progress and cancel.

A job is a run (find, download, frames), a render (the same frames in another view) or an
export (compose, then write a file).
The web page follows the current job through Server-Sent Events; each event is a snapshot
of the job plus any frames made since the last event.
"""

from __future__ import annotations

import itertools
import logging
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from satlapse.compose import FADE_STEP_MS, ExportError, export_name, length_seconds, output_size, pictures, plan
from satlapse.models import ExportConfig, RunConfig
from satlapse.pipeline import Cancelled, Pipeline, Progress, RunError
from satlapse.runs import RunStore
from satlapse.sources import NotAvailable, SearchError, get_source

log = logging.getLogger(__name__)

READABLE = (RunError, SearchError, NotAvailable, ExportError)


class Busy(Exception):
    pass


@dataclass
class Job:
    id: int
    kind: str  # "run", "render" or "export"
    title: str
    run_id: str | None = None
    status: str = "running"  # running, done, failed, cancelled
    stage: str = "start"
    done: int = 0
    total: int = 0
    message: str = ""
    percent: float = 0.0
    error: str | None = None
    result: dict | None = None
    frames: list[dict] = field(default_factory=list)
    version: int = 0
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def finished(self) -> bool:
        return self.status != "running"

    def update(self, **changes) -> None:
        with self.lock:
            for k, v in changes.items():
                setattr(self, k, v)
            self.version += 1

    def add_frame(self, frame: dict, **changes) -> None:
        with self.lock:
            self.frames.append(frame)
            for k, v in changes.items():
                setattr(self, k, v)
            self.version += 1

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            return {
                "id": self.id, "kind": self.kind, "title": self.title, "run_id": self.run_id,
                "status": self.status, "stage": self.stage, "done": self.done, "total": self.total,
                "message": self.message, "percent": round(self.percent, 1), "error": self.error,
                "result": self.result, "version": self.version,
                "frame_count": len(self.frames), "frames": self.frames[since:],
            }


class JobRunner:
    def __init__(self):
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._thread: threading.Thread | None = None
        self.current: Job | None = None

    def busy(self) -> bool:
        return self.current is not None and not self.current.finished

    def start(self, kind: str, title: str, work: Callable[[Job], dict | None], run_id: str | None = None) -> Job:
        with self._lock:
            if self.busy():
                raise Busy
            job = Job(next(self._ids), kind, title, run_id=run_id)
            self.current = job
            self._thread = threading.Thread(target=self._run, args=(job, work), daemon=True, name=f"job-{job.id}")
            self._thread.start()
        return job

    def _run(self, job: Job, work: Callable[[Job], dict | None]) -> None:
        try:
            result = work(job)
            job.update(status="done", percent=100.0, result=result, message="Done")
        except Cancelled:
            job.update(status="cancelled", message="Cancelled")
        except READABLE as e:
            job.update(status="failed", error=str(e))
        except Exception as e:  # noqa: BLE001 - anything else still ends the job with a message
            log.exception("Job %s failed", job.id)
            job.update(status="failed", error=f"Something went wrong: {e}")

    def cancel(self) -> bool:
        job = self.current
        if job is None or job.finished:
            return False
        job.cancel.set()
        job.update(message="Cancelling…")
        return True

    def wait(self, timeout: float | None = None) -> None:
        """Wait for the current job to end (tests and shutdown)."""
        if self._thread is not None:
            self._thread.join(timeout)


# ------------------------------------------------------------------ runs

def run_work(pipeline: Pipeline, config: RunConfig) -> Callable[[Job], dict]:
    def work(job: Job) -> dict:
        state = {"downloading": False}

        def progress(p: Progress) -> None:
            if p.stage == "find":
                percent = 3.0 if p.run_id else 1.0
            elif p.stage == "download":
                state["downloading"] = True
                percent = 5 + 75 * p.done / max(1, p.total)
            else:
                base = 80 if state["downloading"] else 5
                half = 0.4 if p.stage == "check" else 0.6
                percent = base + (100 - base) * ((1 - half if p.stage == "frames" else 0) + half * p.done / max(1, p.total))
            changes = {"stage": p.stage, "done": p.done, "total": p.total, "message": p.message, "percent": percent}
            if p.run_id:
                changes["run_id"] = p.run_id
            if p.frame is not None:
                job.add_frame(p.frame, **changes)
            else:
                job.update(**changes)

        data = pipeline.run(config, progress=progress, cancel=job.cancel)
        return {"run_id": data["id"], "stats": data["stats"], "mode": config.mode}

    return work


def render_work(pipeline: Pipeline, run_id: str, view: str | None = None,
                steady: bool | None = None) -> Callable[[Job], dict]:
    """Draw a run's frames again in another view, or with steady light on or off, from the cache."""
    def work(job: Job) -> dict:
        state = {"base": 0.0}  # comparing the light comes first, when it is on

        def progress(p: Progress) -> None:
            if p.stage == "check":
                state["base"] = 35.0
            start, end = (0.0, 35.0) if p.stage == "check" else (state["base"], 100.0)
            job.update(stage="light" if p.stage == "check" else "render", done=p.done, total=p.total,
                       message=p.message, percent=start + (end - start) * p.done / max(1, p.total))

        config = pipeline.render(run_id, view, steady, progress=progress, cancel=job.cancel)["config"]
        return {"run_id": run_id, "view": config["view"], "steady": config["steady"],
                "changed": "view" if view else "steady"}

    return work


# ------------------------------------------------------------------ exports

def export_work(store: RunStore, run_id: str, config: ExportConfig, ffmpeg: str | None = None) -> Callable[[Job], dict]:
    from satlapse import exporters

    def work(job: Job) -> dict:
        run = store.read(run_id)
        if run is None:
            raise ExportError("This run no longer exists.")
        folder = store.path(run_id)
        chosen = [f for f in run["frames"] if f["include"]]
        if not chosen:
            raise ExportError("No frames are in the video. Tick at least one frame in the strip.")
        frames = [(folder / f["image"], folder / f["stamp"] if f.get("stamp") else None) for f in chosen]
        rc = run["config"]
        source = get_source(rc["source"])
        credit = source.credit(int(chosen[0]["date"][:4]))
        exports = folder / "exports"
        exports.mkdir(exist_ok=True)
        name = export_name(run["title"], rc["start"], rc["end"], config.format, {p.name for p in exports.iterdir()})
        cancelled = job.cancel.is_set

        if config.format == "zip":
            job.update(stage="zip", total=len(chosen), message="Adding frames")
            names = [(f"{n:03d}_{f['date']}.png", folder / f["image"]) for n, f in enumerate(chosen, 1)]
            years = sorted({f["date"][:4] for f in chosen})
            note = "\n".join([f"{run['title']}: {len(chosen)} frames, {rc['start']} to {rc['end']}.", "",
                              *(source.credit(int(y)) for y in years), "",
                              "Made with satlapse: https://github.com/kcow3/satlapse", ""])
            exporters.write_zip(names, note, exports / name, _progress(job, len(chosen)), cancelled)
            return {"name": name}

        with Image.open(frames[0][0]) as first:
            frame_size = first.size
        shots = plan(len(frames), config, FADE_STEP_MS[config.format])
        size = output_size(rc["area"]["aspect"], frame_size, config.size)
        info = {"name": name, "width": size[0], "height": size[1], "seconds": length_seconds(shots)}
        stream = pictures(frames, shots, size, config, credit)
        job.update(stage="compose", total=len(shots), message="Making pictures")

        if config.format in ("gif", "webp"):
            exporters.check_memory(config.format, len(shots), size)
            write = exporters.write_gif if config.format == "gif" else exporters.write_webp
            write(stream, exports / name, _progress(job, len(shots), share=0.85), cancelled)
            return info

        work_dir = exports / ".mp4"
        share = 0.8 if config.encoder == "ffmpeg" else 1.0
        listing = exporters.write_pictures(stream, work_dir, _progress(job, len(shots), share=share), cancelled)
        if config.encoder == "ffmpeg":
            if not ffmpeg:
                raise ExportError("FFmpeg was not found. Install it, or make the MP4 in the browser.")
            job.update(stage="encode", message="Encoding MP4 with FFmpeg")
            try:
                exporters.write_mp4_ffmpeg(ffmpeg, work_dir, listing, exports / name)
            finally:
                _clear(work_dir)
            return info
        base = f"/files/runs/{run_id}/exports/.mp4/"
        return {**info, "pictures": [{"url": base + n, "ms": ms} for n, ms in listing]}

    return work


def _progress(job: Job, total: int, share: float = 1.0) -> Callable[[int], None]:
    def report(done: int) -> None:
        job.update(done=done, total=total, percent=100 * share * done / max(1, total))
    return report


def _clear(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
