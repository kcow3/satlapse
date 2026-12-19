"""Steady light: take the flicker out of a timelapse.

Haze, sun height and differences between satellites make the whole picture jump in brightness and
colour from one frame to the next, even when nothing on the ground changed. Each frame is
matched to the frames around it: for every layer (a colour band, or the index an index view
shows), one brightness (offset) and one contrast (gain) for the whole picture, like the sliders
of a photo editor. Nothing is painted or moved, so anything that changed in one part of the
picture keeps its difference from the rest.

The frames around it are summed up by their per-pixel median, so one odd frame does not
pull its neighbours along, and slow changes (seasons, a growing town) stay: only what differs from
the frames just before and after is evened out.

All of this works on small copies of the frames, so it takes seconds even for long runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from satlapse.clouds import BAD
from satlapse.sources.base import SNOW

SAMPLE = 160  # pixels on the long side of the small copies that are compared
NEIGHBOURS = 3  # clear frames before and after
MAX_DAYS = 120  # passes further away than this show another season, so they are not a guide
ROUNDS = 2  # the second round compares with frames that are already evened out
MIN_SHARED = 0.3  # least share of the picture clear in both, or the frame stays as it is
MIN_ALIKE = 0.5  # least correlation for changing the contrast; below it only the brightness is matched
GAIN = (0.6, 1.6)

Fit = list[tuple[float, float]]  # (gain, offset) per layer; empty = leave the frame as it is


@dataclass(frozen=True)
class Sample:
    """A small copy of a frame's layers: (layers, rows, cols) float32, NaN where it is not clear."""

    when: date
    values: np.ndarray


def sample(layers: list[np.ndarray], quality: np.ndarray, when: date) -> Sample:
    h, w = quality.shape
    k = min(h, w, max(1, -(-max(h, w) // SAMPLE)))
    rows, cols = h // k, w // k

    def shrink(a: np.ndarray) -> np.ndarray:
        return a[:rows * k, :cols * k].reshape(rows, k, cols, k).mean((1, 3), dtype=np.float32)

    values = np.stack([shrink(a) for a in layers])
    values[:, shrink(np.isin(quality, (*BAD, SNOW))) > 0.1] = np.nan
    return Sample(when, values)


def match(samples: list[Sample], guides: list[bool], max_days: int | None = MAX_DAYS) -> list[Fit]:
    """The brightness and contrast change for each sample (oldest first). Only frames marked in
    `guides` (the clear ones) are compared with; the others are matched to them."""
    fits: list[Fit] = [[] for _ in samples]
    use = [i for i, g in enumerate(guides) if g]
    for _ in range(ROUNDS):
        evened = {k: adjust(samples[k].values, fits[k]) for k in use}
        fits = []
        for i, s in enumerate(samples):
            near = [k for k in use if max_days is None or abs((samples[k].when - s.when).days) <= max_days]
            before, after = [k for k in near if k < i], [k for k in near if k > i]
            # About as many on both sides, or the first and last frames are pulled towards the middle
            # of the series: plants growing from month to month would look flat at both ends.
            n = min(NEIGHBOURS, max(2, min(len(before), len(after))))
            around = before[-n:] + after[:n]
            if not around:
                fits.append([])
                continue
            fits.append(_fit(s.values, _median([evened[k] for k in [*around, *([i] if guides[i] else [])]])))
    return fits


def adjust(layers: np.ndarray, fit: Fit) -> np.ndarray:
    """(layers, rows, cols) with each layer's gain and offset applied."""
    if not fit:
        return layers
    gain, offset = (np.array(v, np.float32)[:, None, None] for v in zip(*fit, strict=True))
    return layers * gain + offset


def _fit(values: np.ndarray, goal: np.ndarray) -> Fit:
    """Gain and offset per layer that bring `values` closest to `goal`; [] if too little is clear in both."""
    both = np.isfinite(values[0]) & np.isfinite(goal[0])
    if both.mean() < MIN_SHARED:
        return []
    return [_line(v[both], g[both]) for v, g in zip(values, goal, strict=True)]


def _line(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """A robust line y = gain * x + offset: pixels that really changed (a new roof, a harvested
    field) end up far from the line and stop counting. The gain compares the spread of both, because
    least squares would flatten the contrast of every frame a little."""
    w = np.ones_like(x)
    gain = 1.0
    for _ in range(6):
        total = w.sum()
        dx, dy = x - (w * x).sum() / total, y - (w * y).sum() / total
        sxx, syy, sxy = (w * dx * dx).sum(), (w * dy * dy).sum(), (w * dx * dy).sum()
        alike = min(sxx, syy) > total and sxy > MIN_ALIKE * (sxx * syy) ** 0.5  # neither is flat
        gain = float(np.clip((syy / sxx) ** 0.5, *GAIN)) if alike else 1.0
        away = np.abs(dy - gain * dx)
        w = 1 / (1 + (away / (3 * np.median(away) + 1)) ** 2) ** 2
    return gain, float(np.median(y - gain * x))


def _median(stack: list[np.ndarray]) -> np.ndarray:
    """Per-pixel median that skips NaN (much faster than np.nanmedian)."""
    s = np.sort(np.stack(stack), axis=0)  # NaN sorts last
    n = np.isfinite(s).sum(axis=0)
    lo, hi = np.maximum((n - 1) // 2, 0)[None], np.minimum(n // 2, len(stack) - 1)[None]
    return (np.take_along_axis(s, lo, 0)[0] + np.take_along_axis(s, hi, 0)[0]) / 2
