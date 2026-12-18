"""The export sequence: which picture is shown, and for how long, in every export format.

One plan feeds GIF, WebP and MP4 alike: an optional title card, each frame in the video,
optional crossfade steps between frames, and an optional pause on the last frame. Pictures
are made one at a time as they are needed, so long runs never sit in memory all at once.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from satlapse.models import ExportConfig
from satlapse.render import title_card

ASPECT = {"16:9": (16, 9), "1:1": (1, 1), "9:16": (9, 16)}
SHORT_SIDE = {"1080": 1080, "720": 720}
TITLE_MS = 1500
HOLD_MS = 1000
FADE_SHARE = 0.55  # share of each frame's time spent fading into the next
FADE_STEP_MS = {"mp4": 33, "webp": 60, "gif": 60}  # smoother fades in video, fewer pictures in animations
MAX_FADE_STEPS = 15


class ExportError(Exception):
    """An export could not be made. The message is shown to the user."""


@dataclass(frozen=True)
class Shot:
    kind: str  # "title", "frame" or "blend"
    index: int  # frame index (for "blend": the frame being faded out of)
    ms: int
    alpha: float = 0.0  # "blend": how far into the next frame


def output_size(aspect: str, frame_size: tuple[int, int], size: str) -> tuple[int, int]:
    """Pixel size of the export. Even numbers, as video encoders need."""
    if size == "orig":
        w, h = frame_size
        return w // 2 * 2, h // 2 * 2
    a, b = ASPECT[aspect]
    short = SHORT_SIDE[size]
    if a >= b:
        return round(short * a / b / 2) * 2, short
    return short, round(short * b / a / 2) * 2


def plan(count: int, config: ExportConfig, fade_step_ms: int = 33) -> list[Shot]:
    """Every picture of the export in order, with how long it shows."""
    if count < 1:
        raise ExportError("No frames are in the video. Tick at least one frame in the strip.")
    step = 1000 / config.fps
    shots = [Shot("title", 0, TITLE_MS)] if config.title_card else []
    for i in range(count):
        last = i == count - 1
        if config.crossfade and not last:
            fade = step * FADE_SHARE
            n = max(1, min(MAX_FADE_STEPS, math.floor(fade / fade_step_ms)))
            show = round(step - fade)
            fade_ms = round(step) - show  # whole milliseconds, split so the steps add up exactly
            shots.append(Shot("frame", i, show))
            shots += [Shot("blend", i, fade_ms * (k + 1) // n - fade_ms * k // n, (k + 1) / (n + 1)) for k in range(n)]
        else:
            shots.append(Shot("frame", i, round(step) + (HOLD_MS if last and config.hold else 0)))
    return shots


def length_seconds(shots: list[Shot]) -> float:
    return sum(s.ms for s in shots) / 1000


def pictures(frames: list[Path], shots: list[Shot], size: tuple[int, int], config: ExportConfig,
             credit: str) -> Iterator[tuple[Image.Image, int]]:
    """The pictures of the plan, made one at a time: (image, milliseconds)."""
    loaded: dict[int, Image.Image] = {}

    def frame(i: int) -> Image.Image:
        if i not in loaded:
            img = Image.open(frames[i]).convert("RGB")
            if img.size != size:
                img = img.resize(size, Image.Resampling.LANCZOS)
            loaded[i] = img
            for old in [k for k in loaded if k < i - 1]:  # keep only what the next shots need
                del loaded[old]
        return loaded[i]

    for s in shots:
        if s.kind == "title":
            yield title_card(frame(0), config.title, config.subtitle, credit), s.ms
        elif s.kind == "frame":
            yield frame(s.index), s.ms
        else:
            yield Image.blend(frame(s.index), frame(s.index + 1), s.alpha), s.ms


def export_name(title: str, start: str, end: str, ext: str, taken: set[str]) -> str:
    """union-buildings-pretoria-2025-2026.mp4, with -2, -3... if that name is already used."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50].strip("-") or "satlapse"
    span = start[:4] if start[:4] == end[:4] else f"{start[:4]}-{end[:4]}"
    base = f"{slug}-{span}"
    name, n = f"{base}.{ext}", 1
    while name in taken:
        n += 1
        name = f"{base}-{n}.{ext}"
    return name
