"""The export sequence: which picture is shown, and for how long, in every export format.

One plan feeds GIF, WebP and MP4 alike: an optional title card, each frame in the video,
optional crossfade steps between frames, and an optional pause on the last frame. Pictures
are made one at a time as they are needed, so long runs never sit in memory all at once.

A crossfade runs the whole time from one frame to the next (up to FADE_MS), in even steps, so the
picture never stops and starts. The date does not fade: it switches halfway, and stays readable.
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
FADE_MS = 600  # longest fade; slower videos rest on each frame first. Keep in step with studio.js
FADE_STEP_MS = {"mp4": 1000 / 30, "webp": 80, "gif": 80}  # every video frame; fewer pictures in animations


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


def plan(count: int, config: ExportConfig, fade_step_ms: float = FADE_STEP_MS["mp4"]) -> list[Shot]:
    """Every picture of the export in order, with how long it shows."""
    if count < 1:
        raise ExportError("No frames are in the video. Tick at least one frame in the strip.")
    step = 1000 / config.fps
    shots = [Shot("title", 0, TITLE_MS)] if config.title_card else []
    for i in range(count):
        last = i == count - 1
        if config.crossfade and not last:
            total = round(step)
            fade = min(total, FADE_MS)
            # The first of the n steps is the frame itself. Never more steps than video frames fit in the
            # time: each takes at least one, and the extra would be taken from the pause at the end.
            n = max(1, math.floor(fade / fade_step_ms + 0.01))
            ends = [total - fade + fade * (k + 1) // n for k in range(n)]  # whole milliseconds that add up exactly
            shots.append(Shot("frame", i, ends[0]))
            shots += [Shot("blend", i, ends[k] - ends[k - 1], k / n) for k in range(1, n)]
        else:
            shots.append(Shot("frame", i, round(step) + (HOLD_MS if last and config.hold else 0)))
    return shots


def length_seconds(shots: list[Shot]) -> float:
    return sum(s.ms for s in shots) / 1000


class _Frame:
    """A frame at the export size, and the parts a fade needs: the frame without its date, and the date."""

    def __init__(self, path: Path, stamp: Path | None, size: tuple[int, int]):
        with Image.open(path) as img:
            whole = img.convert("RGB")
        self.whole = self.bare = whole if whole.size == size else whole.resize(size, Image.Resampling.LANCZOS)
        self.date = None
        if stamp is None or not stamp.is_file():  # made before dates were saved on their own
            return
        with Image.open(stamp) as img:
            strip = img.convert("RGBA")
        w, h = strip.width // 2, strip.height
        x, y = size[0] / whole.width, size[1] / whole.height
        # The corner at the export size, on whole pixels, and the part of the frame that fills it.
        box = (0, math.floor(size[1] - h * y), min(size[0], math.ceil(w * x)), size[1])
        part = (0, box[1] / y, min(whole.width, box[2] / x), whole.height)
        fit = (box[2], box[3] - box[1])
        bare = whole.copy()
        bare.paste(strip.crop((0, 0, w, h)).convert("RGB"), (0, whole.height - h))
        self.bare = self.whole.copy()
        self.bare.paste(bare.resize(fit, Image.Resampling.LANCZOS, box=part), box[:2])
        date = Image.new("RGBA", whole.size, (0, 0, 0, 0))
        date.paste(strip.crop((w, 0, w * 2, h)), (0, whole.height - h))
        self.date, self.at = date.resize(fit, Image.Resampling.LANCZOS, box=part), box[:2]

    def fade(self, to: _Frame, alpha: float) -> Image.Image:
        if self.date is None or to.date is None:
            return Image.blend(self.whole, to.whole, alpha)
        img = Image.blend(self.bare, to.bare, alpha)
        shown = self if alpha < 0.5 else to
        img.paste(shown.date, shown.at, shown.date)
        return img


def pictures(frames: list[tuple[Path, Path | None]], shots: list[Shot], size: tuple[int, int], config: ExportConfig,
             credit: str) -> Iterator[tuple[Image.Image, int]]:
    """The pictures of the plan, made one at a time: (image, milliseconds). `frames` are the files of
    each frame: the picture, and the strip for fading its date if there is one."""
    loaded: dict[int, _Frame] = {}

    def frame(i: int) -> _Frame:
        if i not in loaded:
            loaded[i] = _Frame(*frames[i], size)
            for old in [k for k in loaded if k < i - 1]:  # keep only what the next shots need
                del loaded[old]
        return loaded[i]

    for s in shots:
        if s.kind == "title":
            yield title_card(frame(0).whole, config.title, config.subtitle, credit), s.ms
        elif s.kind == "frame":
            yield frame(s.index).whole, s.ms
        else:
            yield frame(s.index).fade(frame(s.index + 1), s.alpha), s.ms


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
