"""Saved places: a name, a box, and the settings to reopen it with. Stored in data/places.json."""

from __future__ import annotations

import json
import logging
import shutil
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator

from satlapse.area import Area
from satlapse.files import replace
from satlapse.sources import SOURCES

log = logging.getLogger(__name__)

MAX_PLACES = 200


class Place(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    area: Area
    source: str = "sentinel-2"
    mode: Literal["dates", "monthly", "yearly"] = "dates"
    view: str = "natural"

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("A place needs a name.")
        return v

    @field_validator("source")
    @classmethod
    def _known_source(cls, v: str) -> str:
        if v not in SOURCES:
            raise ValueError(f"Unknown imagery source {v!r}.")
        return v


PlaceList = TypeAdapter(list[Place])


class PlaceStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> list[Place]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                return PlaceList.validate_python(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError, ValidationError) as e:
                kept = self.path.with_suffix(".broken.json")  # the next save would overwrite it
                try:
                    shutil.copyfile(self.path, kept)
                except OSError:
                    pass
                log.warning("Could not read %s (%s); starting with no saved places. A copy is in %s.",
                            self.path, e, kept.name)
                return []

    def save(self, places: list[Place]) -> list[Place]:
        if len(places) > MAX_PLACES:
            raise ValueError(f"At most {MAX_PLACES} saved places.")
        data = PlaceList.dump_python(places, mode="json")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            replace(tmp, self.path)
        return places
