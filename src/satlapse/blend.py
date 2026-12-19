"""Monthly and yearly blends: one cloud-free picture per period from every pass in it.

For each pixel, the blend takes one whole observation: the clear pass whose blue value is
closest to the median of the clear passes. Clouds are bright and shadows dark, so both lose, and
all bands of a pixel come from the same day, which keeps band ratios (plant health, water) true.
Where no pass was clear, the same pick among every pass that saw the pixel fills the hole, and
the pixel keeps the class of the observation picked (cloud, shadow, cloud edge), so the blend's
cloud check judges what is really there.

Bright roofs, pale sand and the like are often called cloud on most passes, while a real cloud
is sometimes missed. So where at least FALSE_FLAG_PASSES passes saw a pixel, an observation
flagged as cloud or cloud edge but too dark in blue for a thick cloud is used too, and the pick
nearest the median lets the many matching "roof" values outvote one odd cloud. A picked false flag
counts as clear. Shadows are never used this way. The blend
then gets the same cloud check as a single pass, so a month that was overcast throughout is
still left out.

Only the clearest passes of each period are downloaded (by the catalogue's cloud cover), so a
40-year yearly blend reads a few hundred passes, not every one. Memory stays small too: at most
MAX_PASSES of the clearest go into one blend, and the bands are blended one at a time.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np

from satlapse.clouds import BAD
from satlapse.sources.base import BANDS, CIRRUS, CLOUD_HIGH, CLOUD_MEDIUM, NO_DATA, UNCLASSIFIED, Pass, Scene

MAX_PASSES = 16
DOWNLOAD_PER_PERIOD = 8
ENOUGH_WHOLE = 3  # with this many clear passes without gaps, passes with gaps are not needed
WHOLE_MAX_CLOUD = 30.0  # percent of the scene, from the catalogue
FALSE_FLAG_PASSES = 3
FALSE_FLAG_MAX_BLUE = 2000  # reflectance x 10 000; thick cloud is far brighter in blue
FLAGS = (CLOUD_MEDIUM, CLOUD_HIGH, CIRRUS)  # cloud and cloud-edge flags that may be false
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class Period:
    key: str  # "2025-06" or "2025"
    label: str  # "Jun 2025" or "2025", stamped on the frame
    first: date  # first day, for sorting and the credit year


def period_of(d: date, mode: str) -> Period:
    if mode == "monthly":
        return Period(f"{d.year}-{d.month:02d}", f"{MONTHS[d.month - 1]} {d.year}", date(d.year, d.month, 1))
    return Period(f"{d.year}", f"{d.year}", date(d.year, 1, 1))


def group(passes: list[Pass], mode: str) -> list[tuple[Period, list[Pass]]]:
    """Passes by month or year, oldest period first."""
    out: dict[str, tuple[Period, list[Pass]]] = {}
    for p in passes:
        period = period_of(p.date, mode)
        out.setdefault(period.key, (period, []))[1].append(p)
    return [out[k] for k in sorted(out)]


def select(passes: list[Pass], mode: str, per_period: int = DOWNLOAD_PER_PERIOD) -> list[Pass]:
    """The passes worth downloading for a blend: the clearest few of each period, oldest first.

    Passes with gaps (Landsat 7 since 2003) fill in only where the period has too few clear passes
    without them: mixed in, their stripes show wherever satellites differ a little, such as on water.
    """
    chosen = []
    for _, group_ in group(passes, mode):
        whole = [p for p in group_ if not p.gaps]
        if sum(p.scene_cloud <= WHOLE_MAX_CLOUD for p in whole) >= ENOUGH_WHOLE:
            group_ = whole
        chosen += sorted(group_, key=lambda p: p.scene_cloud)[:per_period]
    return sorted(chosen, key=lambda p: (p.acquired, p.id))


def clear_share(quality: np.ndarray) -> float:
    return float(np.count_nonzero(~np.isin(quality, BAD))) / quality.size


def pick(qualities: dict[str, np.ndarray], limit: int = MAX_PASSES) -> list[str]:
    """The clearest passes, best first. A period with no clear pass still gets a (cloudy) blend,
    so the strip can show why it was left out; passes that saw nothing are skipped."""
    rank = {pid: (clear_share(q), float(np.count_nonzero(q != NO_DATA)) / q.size) for pid, q in qualities.items()}
    ranked = sorted((pid for pid, (_, seen) in rank.items() if seen > 0), key=lambda pid: rank[pid], reverse=True)
    return ranked[:limit]


def blend(scenes: list[Scene], pass_id: str) -> Scene:
    """One scene from several loaded scenes. The run uses combine() with the cache instead, which
    reads one band at a time."""
    if not scenes:
        raise ValueError("Nothing to blend.")
    bands, quality = combine([s.quality for s in scenes], lambda b: [s.bands[b] for s in scenes])
    return Scene(pass_id=pass_id, acquired=min(s.acquired for s in scenes), platform=platforms(scenes),
                 scene_cloud=round(float(np.mean([s.scene_cloud for s in scenes])), 2), bands=bands, quality=quality)


def combine(qualities: list[np.ndarray], band: Callable[[str], list[np.ndarray]]) -> tuple[dict, np.ndarray]:
    """Blend bands and quality maps of several passes (see the module notes).

    `band(name)` returns that band of every pass, in the order of `qualities`; it is asked for one
    band at a time, so only one band of every pass is in memory at once.
    """
    quality = np.stack(qualities)
    blue = np.stack(band("blue"))
    seen = quality != NO_DATA
    any_seen = seen.any(axis=0)
    usable = ~np.isin(quality, BAD)  # clear
    usable |= (np.isin(quality, FLAGS) & (blue < FALSE_FLAG_MAX_BLUE)
               & (seen.sum(axis=0) >= FALSE_FLAG_PASSES)[None])  # likely false flags
    any_usable = usable.any(axis=0)
    use = np.where(any_usable, usable, seen)  # where nothing is usable, every pass that saw it
    del usable, seen

    pick_ = _nearest_median(blue, use)[None]
    del use, blue
    q = np.take_along_axis(quality, pick_, 0)[0]
    del quality
    q[any_usable & np.isin(q, FLAGS)] = UNCLASSIFIED  # a picked false flag counts as clear
    bands = {}
    for b in BANDS:
        out = np.take_along_axis(np.stack(band(b)), pick_, 0)[0]
        out[~any_seen] = 0
        bands[b] = out
    q[~any_seen] = NO_DATA
    return bands, q


def _nearest_median(stack: np.ndarray, use: np.ndarray) -> np.ndarray:
    """Per pixel, the index of the used observation closest to the median of the used ones."""
    med = _median(stack, use)
    best = np.zeros(med.shape, np.intp)
    best_d = np.full(med.shape, np.inf, np.float32)
    for k in range(stack.shape[0]):  # one pass at a time keeps memory to a few (rows, cols) arrays
        d = np.where(use[k], np.abs(stack[k].astype(np.float32) - med), np.inf)
        better = d < best_d
        best[better], best_d[better] = k, d[better]
    return best


def _median(stack: np.ndarray, use: np.ndarray) -> np.ndarray:
    """Per-pixel median (float32) of the uint16 values marked in `use`; 0 where none are."""
    s = np.sort(np.where(use, stack, np.uint16(65535)), axis=0)  # unused values sort last
    n = use.sum(axis=0)
    lo = np.maximum((n - 1) // 2, 0)[None]
    hi = np.maximum(n // 2, 0)[None]
    med = (np.take_along_axis(s, lo, 0)[0].astype(np.float32) + np.take_along_axis(s, hi, 0)[0]) / 2
    return np.where(n > 0, med, np.float32(0))


def platforms(scenes) -> str:
    """'Landsat 5 + 7', 'Sentinel-2' or just 'Landsat 8', from anything with a .platform."""
    names = sorted({s.platform for s in scenes})
    if len(names) == 1:
        return names[0]
    if all(n.startswith("Landsat ") for n in names):
        return "Landsat " + " + ".join(n.removeprefix("Landsat ") for n in names)
    if all(n.startswith("Sentinel-2") for n in names):
        return "Sentinel-2"
    return " + ".join(names)
