"""Turning scenes into pictures: colour, enlargement, and the date and credit on every frame."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from satlapse.sources.base import Scene

NO_DATA_RGB = (34, 34, 38)
NATURAL_MAX = 0.30  # reflectance shown as full brightness
GAMMA = 1.2
MIN_SHORT_SIDE = 600  # small boxes are enlarged so the stamps stay readable
MAX_LONG_SIDE = 2000


def stretch(reflectance: np.ndarray, low: float, high: float, gamma: float = GAMMA) -> np.ndarray:
    """Reflectance -> 0..255, with a gentle gamma that lifts the darker land."""
    v = np.clip((reflectance - low) / (high - low), 0, 1) ** (1 / gamma)
    return np.round(v * 255).astype(np.uint8)


def natural(scene: Scene) -> np.ndarray:
    """What your eyes would see: red, green and blue, as (rows, cols, 3) uint8."""
    rgb = np.stack([scene.bands[b] for b in ("red", "green", "blue")], axis=-1)
    out = stretch(rgb.astype(np.float32) / 10000, 0.0, NATURAL_MAX)
    out[scene.quality == 0] = NO_DATA_RGB
    return out


def scale_factor(width: int, height: int) -> int:
    """Whole-number enlargement: short side at least 600 px, long side at most 2000 px."""
    f = max(1, math.ceil(MIN_SHORT_SIDE / min(width, height)))
    while f > 1 and max(width, height) * f > MAX_LONG_SIDE:
        f -= 1
    return f


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def frame_image(rgb: np.ndarray, label: str, credit: str) -> Image.Image:
    """Enlarged frame with the date bottom-left and the imagery credit bottom-right."""
    h, w = rgb.shape[:2]
    f = scale_factor(w, h)
    img = Image.fromarray(rgb, "RGB")
    if f > 1:
        img = img.resize((w * f, h * f), Image.Resampling.LANCZOS)
    stamp(img, label, credit)
    return img


def stamp(img: Image.Image, label: str, credit: str) -> None:
    w, h = img.size
    scale = math.sqrt(w * h)
    big, small = _font(max(14, round(scale / 24))), _font(max(10, round(scale / 52)))
    margin = max(8, round(scale / 60))
    draw = ImageDraw.Draw(img)
    style = {"fill": (255, 255, 255), "stroke_fill": (0, 0, 0)}

    lb = draw.textbbox((0, 0), label, font=big, stroke_width=2)
    cb = draw.textbbox((0, 0), credit, font=small, stroke_width=1)
    label_w, label_h = lb[2] - lb[0], lb[3] - lb[1]
    credit_w, credit_h = cb[2] - cb[0], cb[3] - cb[1]

    label_xy = (margin - lb[0], h - margin - label_h - lb[1])
    draw.text(label_xy, label, font=big, stroke_width=2, **style)
    if margin + label_w + margin * 2 + credit_w + margin <= w:
        credit_xy = (w - margin - credit_w - cb[0], h - margin - credit_h - cb[1])
    else:  # no room beside the date: put the credit on a line above it
        credit_xy = (margin - cb[0], h - margin - label_h - margin // 2 - credit_h - cb[1])
    draw.text(credit_xy, credit, font=small, stroke_width=1, **style)


def thumbnail(img: Image.Image, width: int = 320) -> Image.Image:
    if img.width <= width:
        return img.copy()
    return img.resize((width, max(1, round(img.height * width / img.width))), Image.Resampling.LANCZOS)
