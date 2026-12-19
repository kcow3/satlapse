"""Downloaded scenes, one compressed file per pass and grid.

Layout: <data>/cache/<source>/<grid id>/<pass id>.npz. Files are written atomically, so an
interrupted download never leaves a half file. Deleting the cache only means downloading again.
"""

from __future__ import annotations

import json
import logging
import os
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np

from satlapse.area import Grid
from satlapse.files import replace
from satlapse.sources.base import BANDS, Scene

log = logging.getLogger(__name__)
FORMAT = 1


class SceneCache:
    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, source: str, grid: Grid, pass_id: str) -> Path:
        return self.root / source / grid.id / f"{pass_id}.npz"

    def has(self, source: str, grid: Grid, pass_id: str) -> bool:
        return self.path(source, grid, pass_id).is_file()

    def prepare(self, source: str, grid: Grid) -> None:
        """Create the grid's folder, with a note of the grid for anyone looking inside."""
        folder = self.root / source / grid.id
        folder.mkdir(parents=True, exist_ok=True)
        note = folder / "grid.json"
        if not note.exists():
            note.write_text(json.dumps(grid.__dict__), encoding="utf-8")

    def save(self, source: str, grid: Grid, scene: Scene) -> Path:
        path = self.path(source, grid, scene.pass_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"format": FORMAT, "pass_id": scene.pass_id, "acquired": scene.acquired.isoformat(),
                "platform": scene.platform, "scene_cloud": scene.scene_cloud}
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.{id(scene)}.tmp")
        with open(tmp, "wb") as f:
            np.savez_compressed(f, quality=scene.quality, meta=np.array(json.dumps(meta)),
                                **{b: scene.bands[b] for b in BANDS})
        replace(tmp, path)
        return path

    def load(self, source: str, grid: Grid, pass_id: str, bands: tuple[str, ...] = BANDS) -> Scene | None:
        """A pass with the bands asked for; each is stored separately, so fewer bands load faster."""
        path = self.path(source, grid, pass_id)
        try:
            with np.load(path) as z:
                meta = json.loads(str(z["meta"]))
                values = {b: z[b] for b in bands}
                quality = z["quality"]
        except FileNotFoundError:
            return None
        except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
            log.warning("Ignoring a damaged cache file %s (%s); it will be downloaded again.", path, e)
            path.unlink(missing_ok=True)
            return None
        if quality.shape != grid.shape:
            return None
        return Scene(pass_id=meta["pass_id"], acquired=datetime.fromisoformat(meta["acquired"]),
                     platform=meta["platform"], scene_cloud=meta["scene_cloud"], bands=values, quality=quality)

    def load_quality(self, source: str, grid: Grid, pass_id: str) -> np.ndarray | None:
        """Only the quality map: enough for the preview, and quick."""
        return self.load_array(source, grid, pass_id, "quality")

    def load_array(self, source: str, grid: Grid, pass_id: str, name: str) -> np.ndarray | None:
        """One band (or "quality") of a cached pass; each is stored separately, so this reads only it."""
        path = self.path(source, grid, pass_id)
        try:
            with np.load(path) as z:
                a = z[name]
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            return None
        return a if a.shape == grid.shape else None
