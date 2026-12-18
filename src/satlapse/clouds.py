"""Deciding which passes are clear enough to be a frame.

Two tests, because the quality map misses small clouds: a limit on everything that spoils
the picture (cloud, shadow, cirrus, gaps), and a much lower limit on solid cloud. Solid cloud
counts only "cores", pixels whose four neighbours are cloud too, so scattered single-pixel
flags (often bright roofs) do not throw away a clear day.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from satlapse.sources.base import CIRRUS, CLOUD_HIGH, CLOUD_MEDIUM, NO_DATA, SATURATED, SHADOW

BAD = (NO_DATA, SATURATED, SHADOW, CLOUD_MEDIUM, CLOUD_HIGH, CIRRUS)
CLOUD = (CLOUD_MEDIUM, CLOUD_HIGH)


@dataclass(frozen=True)
class Limits:
    coverage: float  # least share of the box the satellite must have seen
    bad: float  # most share of cloud, shadow, cirrus or gaps
    core: float  # most share of solid cloud cores


LIMITS = {
    "relaxed": Limits(coverage=0.95, bad=0.15, core=0.01),
    "balanced": Limits(coverage=0.98, bad=0.05, core=0.002),
    "strict": Limits(coverage=0.995, bad=0.01, core=0.0002),
}


@dataclass(frozen=True)
class Verdict:
    keep: bool
    reason: str
    coverage: float
    bad: float
    core: float
    why: str = "clear"  # short code for grouping: clear, gaps, cloud, core (and same-day, set later)

    def to_json(self) -> dict:
        return {"keep": self.keep, "reason": self.reason, "why": self.why, "coverage": round(self.coverage, 4),
                "bad": round(self.bad, 4), "core": round(self.core, 5)}


def cloud_cores(quality: np.ndarray) -> np.ndarray:
    """Cloud pixels whose four neighbours are cloud too. The box edge counts as cloud."""
    cloud = np.isin(quality, CLOUD)
    padded = np.pad(cloud, 1, constant_values=True)
    return (cloud & padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:])


def pct(share: float) -> str:
    """0.004 -> '0.4%', 0.23 -> '23%'."""
    return f"{share:.1%}" if share < 0.1 else f"{share:.0%}"


def screen(quality: np.ndarray, strictness: str = "balanced") -> Verdict:
    lim = LIMITS[strictness]
    size = quality.size
    coverage = float(np.count_nonzero(quality != NO_DATA)) / size
    bad = float(np.count_nonzero(np.isin(quality, BAD))) / size
    core = float(np.count_nonzero(cloud_cores(quality))) / size
    if coverage < lim.coverage:
        reason, why = f"The satellite only saw {pct(coverage)} of the box", "gaps"
    elif bad > lim.bad:
        reason, why = f"Cloud or shadow over {pct(bad)} of the box", "cloud"
    elif core > lim.core:
        reason, why = f"A small, solid cloud ({pct(core)} of the box)", "core"
    else:
        return Verdict(True, "Clear" if bad < 0.005 else f"Clear ({pct(bad)} cloud or shadow)", coverage, bad, core)
    return Verdict(False, reason, coverage, bad, core, why)
