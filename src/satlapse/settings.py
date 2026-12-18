"""Runtime settings. Everything can be overridden with SATLAPSE_* environment variables.

No secrets live here: satlapse needs none. A future source that needs an API key
reads it from its own environment variable.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path

HOST = "127.0.0.1"  # local only, never exposed to the network

DEFAULT_STREET_STYLE = "https://tiles.openfreemap.org/styles/dark"
DEFAULT_SATELLITE_TILES = (
    "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg"
)
SATELLITE_ATTRIBUTION = (
    '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless 2016</a> '
    "by EOX IT Services GmbH (CC BY 4.0)"
)
DEFAULT_NOMINATIM = "https://nominatim.openstreetmap.org/search"


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path.cwd() / "data")
    port: int = 8000
    street_style_url: str = DEFAULT_STREET_STYLE
    satellite_tiles_url: str = DEFAULT_SATELLITE_TILES
    nominatim_url: str = DEFAULT_NOMINATIM
    ffmpeg: str | None = None  # optional, for making MP4 without the browser; never bundled

    @property
    def host(self) -> str:
        return HOST

    @property
    def places_file(self) -> Path:
        return self.data_dir / "places.json"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None, **overrides) -> Settings:
        env = os.environ if env is None else env
        s = cls()
        if v := env.get("SATLAPSE_DATA_DIR"):
            s = replace(s, data_dir=Path(v).expanduser())
        if v := env.get("SATLAPSE_PORT"):
            s = replace(s, port=_port(v))
        if v := env.get("SATLAPSE_STREET_STYLE"):
            s = replace(s, street_style_url=v)
        if v := env.get("SATLAPSE_SATELLITE_TILES"):
            s = replace(s, satellite_tiles_url=v)
        if v := env.get("SATLAPSE_NOMINATIM_URL"):
            s = replace(s, nominatim_url=v)
        s = replace(s, ffmpeg=find_ffmpeg(env))
        return replace(s, **overrides) if overrides else s


def _port(v: str) -> int:
    try:
        p = int(v)
    except ValueError:
        raise ValueError(f"SATLAPSE_PORT must be a number, got {v!r}") from None
    if not 1 <= p <= 65535:
        raise ValueError(f"SATLAPSE_PORT must be 1-65535, got {p}")
    return p


def find_ffmpeg(env: dict[str, str] | None = None) -> str | None:
    """FFmpeg from SATLAPSE_FFMPEG, or on PATH. None if it is not installed."""
    env = os.environ if env is None else env
    if v := env.get("SATLAPSE_FFMPEG"):
        return v if Path(v).expanduser().is_file() else None
    return shutil.which("ffmpeg")
