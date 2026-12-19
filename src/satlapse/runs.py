"""Run folders: <data>/runs/<id>/ with run.json, frames/, thumbs/ and stamps/ (dates, for fades).

Ids are the start time (YYYYMMDD-HHMMSS). Only folders whose names match that pattern are
ever pruned, so nothing else in the data folder can be deleted by accident.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

from satlapse.files import replace

RUN_ID = re.compile(r"^\d{8}-\d{6}$")
EXPORT_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,100}\.(mp4|webp|gif|zip)$")
KEEP_RUNS = 20
FOLDERS = ("frames", "thumbs", "stamps")


class RunStore:
    def __init__(self, root: Path, keep: int = KEEP_RUNS):
        self.root = Path(root)
        self.keep = keep
        self.lock = threading.RLock()  # run.json is read, changed and written by more than one thread

    def create(self, now: datetime | None = None) -> tuple[str, Path]:
        """A new, empty run folder. Old runs beyond the limit are pruned first."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.prune(self.keep - 1)
        # Ids sort in time order and never repeat: if one is taken (or newer), move on a second.
        newest = max(self.ids(), default="")
        when = now or datetime.now()
        while (run_id := when.strftime("%Y%m%d-%H%M%S")) <= newest or (self.root / run_id).exists():
            when += timedelta(seconds=1)
        path = self.root / run_id
        for name in FOLDERS:
            (path / name).mkdir(parents=True)
        return run_id, path

    def ids(self) -> list[str]:
        """Run ids, newest first."""
        if not self.root.is_dir():
            return []
        return sorted((p.name for p in self.root.iterdir() if p.is_dir() and RUN_ID.match(p.name)), reverse=True)

    def path(self, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise ValueError(f"Not a run id: {run_id!r}")
        return self.root / run_id

    def read(self, run_id: str) -> dict | None:
        path = self.path(run_id) / "run.json"
        try:
            with self.lock:  # not while it is being replaced
                return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def write(self, run_id: str, data: dict) -> None:
        with self.lock:
            path = self.path(run_id) / "run.json"
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            replace(tmp, path)

    def set_included(self, run_id: str, include: dict[str, bool]) -> dict | None:
        """Frame review: put frames in the video or leave them out. Returns the updated run."""
        with self.lock:
            data = self.read(run_id)
            if data is None:
                return None
            for f in data["frames"]:
                if f["id"] in include:
                    f["include"] = bool(include[f["id"]])
            self.write(run_id, data)
            return data

    def delete(self, run_id: str) -> bool:
        path = self.path(run_id)
        if not path.is_dir():
            return False
        shutil.rmtree(path)
        return True

    def exports(self, run_id: str) -> list[dict]:
        """Finished exports, newest first."""
        folder = self.path(run_id) / "exports"
        if not folder.is_dir():
            return []
        files = [p for p in folder.iterdir() if p.is_file() and EXPORT_NAME.match(p.name)]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return [{"name": p.name, "bytes": p.stat().st_size, "url": f"/files/runs/{run_id}/exports/{p.name}"} for p in files]

    def file(self, run_id: str, rel: str) -> Path | None:
        """A file inside a run folder, or None. Never anything outside it."""
        base = self.path(run_id).resolve()
        target = (base / rel).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            return None
        return target

    def prune(self, keep: int) -> list[str]:
        removed = []
        for run_id in self.ids()[max(0, keep):]:
            shutil.rmtree(self.path(run_id), ignore_errors=True)
            removed.append(run_id)
        return removed
