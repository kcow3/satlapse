"""Run folders: <data>/runs/<id>/ with run.json, frames/ and thumbs/.

Ids are the start time (YYYYMMDD-HHMMSS). Only folders whose names match that pattern are
ever pruned, so nothing else in the data folder can be deleted by accident.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

RUN_ID = re.compile(r"^\d{8}-\d{6}$")
KEEP_RUNS = 20


class RunStore:
    def __init__(self, root: Path, keep: int = KEEP_RUNS):
        self.root = Path(root)
        self.keep = keep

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
        (path / "frames").mkdir(parents=True)
        (path / "thumbs").mkdir()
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
        try:
            return json.loads((self.path(run_id) / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def write(self, run_id: str, data: dict) -> None:
        path = self.path(run_id) / "run.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def prune(self, keep: int) -> list[str]:
        removed = []
        for run_id in self.ids()[max(0, keep):]:
            shutil.rmtree(self.path(run_id), ignore_errors=True)
            removed.append(run_id)
        return removed
