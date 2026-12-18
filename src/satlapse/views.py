"""The ways a timelapse can be shown, with plain-language explanations.

Colour rule: magnitude uses one hue; a signed index uses two hues with grey at zero.
Never rainbow.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Legend:
    stops: tuple[str, ...]
    left: str
    right: str


@dataclass(frozen=True)
class View:
    key: str
    name: str
    explain: str  # may contain <b> for the lead phrase
    bands: tuple[str, ...]
    legend: Legend | None = None

    def to_json(self) -> dict:
        d = {"key": self.key, "name": self.name, "explain": self.explain, "bands": list(self.bands)}
        if self.legend:
            d["legend"] = {"stops": list(self.legend.stops), "left": self.legend.left, "right": self.legend.right}
        return d


GREEN = ("#f1f6ee", "#cfe5c2", "#a6d196", "#78b96b", "#4c9a48", "#2a7a33", "#145a22", "#0a3f17")
BLUE = ("#9dc8f7", "#338ced", "#1b64be", "#0e3d7e")
RED = ("#f7b3b0", "#eb6263", "#c93334", "#7d1a1b")
SAND = ("#e2dbd0", "#c2b29b", "#94806a", "#64543f")
MID = "#efefef"


def _diverging(neg: tuple[str, ...], pos: tuple[str, ...]) -> tuple[str, ...]:
    return (*reversed(neg), MID, *pos)


VIEWS: dict[str, View] = {
    v.key: v
    for v in (
        View(
            "natural",
            "Natural colour",
            "<b>What your eyes would see from space.</b> Plants are green-brown, roofs grey or red, "
            "water dark. Satellite colour is flatter than a phone photo.",
            ("red", "green", "blue"),
        ),
        View(
            "infrared",
            "Infrared",
            "<b>Plants glow red.</b> Healthy vegetation reflects lots of infrared light, so it shows bright red; "
            "towns look blue-grey and water almost black. Great for spotting where things are green.",
            ("nir", "red", "green"),
        ),
        View(
            "plants",
            "Plant health",
            "<b>How green and leafy an area is</b> (NDVI). Darker green means denser, healthier plants; "
            "pale means bare ground, buildings or dry grass. Water is dark grey.",
            ("nir", "red"),
            Legend((GREEN[0], GREEN[2], GREEN[4], GREEN[6]), "Bare / dry", "Lush"),
        ),
        View(
            "water",
            "Water",
            "<b>Where the water is</b> (NDWI). Blue is open water; land is shown in muted browns. "
            "Watch dams and lakes grow and shrink.",
            ("green", "nir"),
            Legend(_diverging(SAND[1::2], BLUE[1::2]), "Dry land", "Water"),
        ),
        View(
            "builtup",
            "Built-up",
            "<b>Buildings, roads and bare ground</b> (NDBI). Red means built-up or bare, blue means vegetation. "
            "Good for watching a town grow. Water is dark grey.",
            ("swir16", "nir"),
            Legend(_diverging(BLUE[1::2], RED[1::2]), "Plants", "Built-up"),
        ),
    )
}
