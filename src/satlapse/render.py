"""Turning scenes into pictures: colour, enlargement, and the date and credit on every frame."""

from __future__ import annotations

import functools
import math
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from satlapse.light import Fit, adjust
from satlapse.sources.base import Scene
from satlapse.views import VIEWS, Legend

NO_DATA_RGB = (34, 34, 38)
# Colour views: the bands shown as red, green and blue, and the reflectance shown as full brightness.
COLOURS = {
    "natural": {"red": 0.30, "green": 0.30, "blue": 0.30},
    "infrared": {"nir": 0.50, "red": 0.25, "green": 0.25},  # healthy plants glow red
}
# Index views: (a, b, low, high). The index (a - b) / (a + b) is coloured along the view's legend
# from low to high; values beyond either end get the end colour.
INDEX = {
    "plants": ("nir", "red", 0.0, 0.8),  # NDVI
    "water": ("green", "nir", -0.6, 0.6),  # NDWI
    "builtup": ("swir16", "nir", -0.4, 0.4),  # NDBI
}
WATER_RGB = (38, 46, 58)  # water in the plant and built-up views, which say nothing about it
WATER_NDWI = 0.05
GAMMA = 1.2
MIN_SHORT_SIDE = 600  # small boxes are enlarged so the stamps stay readable
MAX_LONG_SIDE = 2000
# Fonts for the title card, from the computer satlapse runs on (nothing is bundled). Pillow's
# built-in font, used for the date and credit stamps, only has plain English letters.
TEXT_FONTS = ("segoeui.ttf", "arial.ttf", "/System/Library/Fonts/Helvetica.ttc", "/Library/Fonts/Arial.ttf",
              "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "NotoSans-Regular.ttf")
ASCII = str.maketrans({"–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "·": "-", "×": "x"})


def stretch(reflectance: np.ndarray, low: float, high: float, gamma: float = GAMMA) -> np.ndarray:
    """Reflectance -> 0..255, with a gentle gamma that lifts the darker land."""
    v = np.clip((reflectance - low) / (high - low), 0, 1) ** (1 / gamma)
    return np.round(v * 255).astype(np.uint8)


def view_bands(view: str) -> tuple[str, ...]:
    """The bands a view's layers are made of."""
    return COLOURS[view] if view in COLOURS else INDEX[view][:2]


def view_layers(scene: Scene, view: str) -> list[np.ndarray]:
    """What steady light evens out: the three colour bands, or the index itself (x 10 000) in an
    index view. Changing the two bands of an index one by one would bend their ratio."""
    if view in COLOURS:
        return [scene.bands[b] for b in COLOURS[view]]
    return [index_values(scene, *INDEX[view][:2]) * 10000]


def colour_view(scene: Scene, view: str, light: Fit) -> np.ndarray:
    """Three bands shown as red, green and blue, as (rows, cols, 3) uint8."""
    bands = adjust(np.stack(view_layers(scene, view)).astype(np.float32), light) / 10000
    out = np.stack([stretch(v, 0.0, high) for v, high in zip(bands, COLOURS[view].values(), strict=True)], axis=-1)
    out[scene.quality == 0] = NO_DATA_RGB
    return out


def natural(scene: Scene) -> np.ndarray:
    """What your eyes would see."""
    return colour_view(scene, "natural", [])


def index_values(scene: Scene, a: str, b: str) -> np.ndarray:
    """(a - b) / (a + b), from -1 to 1; 0 where both bands are 0."""
    va, vb = scene.bands[a].astype(np.float32), scene.bands[b].astype(np.float32)
    return (va - vb) / np.maximum(va + vb, 1.0)


def ramp(stops: tuple[str, ...], t: np.ndarray) -> np.ndarray:
    """Colours for t in 0..1 along evenly spaced hex stops, as float 0..255 (rows, cols, 3)."""
    rgb = np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in stops], np.float32)
    x = np.linspace(0, 1, len(stops))
    return np.stack([np.interp(t, x, rgb[:, c]) for c in range(3)], axis=-1)


def index_view(scene: Scene, key: str, light: Fit) -> np.ndarray:
    """An index coloured along its legend, lightly shaded by brightness so streets and fields
    stay recognisable."""
    low, high = INDEX[key][2:]
    index = adjust(np.stack(view_layers(scene, key)), light)[0] / 10000
    t = np.clip((index - low) / (high - low), 0, 1)
    colour = ramp(VIEWS[key].legend.stops, t)
    lum = natural(scene).astype(np.float32).mean(axis=-1) / 255
    shade = np.clip(0.85 + 0.6 * (lum - np.median(lum)), 0.7, 1.15)
    out = np.clip(colour * shade[..., None], 0, 255).astype(np.uint8)
    if key != "water":
        out[index_values(scene, "green", "nir") > WATER_NDWI] = WATER_RGB
    out[scene.quality == 0] = NO_DATA_RGB
    return out


def view_image(scene: Scene, view: str, light: Fit | None = None) -> np.ndarray:
    """The scene shown in a view, as (rows, cols, 3) uint8, with its light evened out if given."""
    if view in COLOURS:
        return colour_view(scene, view, light or [])
    if view in INDEX:
        return index_view(scene, view, light or [])
    raise ValueError(f"Unknown view {view!r}")


def scale_factor(width: int, height: int) -> int:
    """Whole-number enlargement: short side at least 600 px, long side at most 2000 px."""
    f = max(1, math.ceil(MIN_SHORT_SIDE / min(width, height)))
    while f > 1 and max(width, height) * f > MAX_LONG_SIDE:
        f -= 1
    return f


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


@functools.cache
def system_font() -> str | None:
    """The first title font this computer has, or None."""
    for name in TEXT_FONTS:
        try:
            ImageFont.truetype(name, 12)
            return name
        except OSError:
            continue
    return None


def plain(text: str) -> str:
    """Text the built-in font can draw: accents dropped, dashes and quotes simplified."""
    text = unicodedata.normalize("NFKD", text.translate(ASCII))
    return "".join(c for c in text if c.isascii() and not unicodedata.combining(c))


def frame_image(rgb: np.ndarray, label: str, credit: str, view: str = "natural") -> tuple[Image.Image, Image.Image]:
    """Enlarged frame with the date bottom-left and the imagery credit bottom-right, and the strip
    for fading its date (see stamp). Views with a colour scale get a small legend top-right, so a
    shared video still explains its colours."""
    h, w = rgb.shape[:2]
    f = scale_factor(w, h)
    img = Image.fromarray(rgb, "RGB")
    if f > 1:
        img = img.resize((w * f, h * f), Image.Resampling.LANCZOS)
    strip = stamp(img, label, credit)
    v = VIEWS[view]
    if v.legend:
        img = stamp_legend(img, v.name, v.legend)
    return img, strip


def stamp_legend(img: Image.Image, name: str, legend: Legend) -> Image.Image:
    """View name, colour bar and its two ends, on a dark panel in the top-right corner."""
    w, h = img.size
    scale = math.sqrt(w * h)
    font = _font(max(10, round(scale / 52)))
    margin, pad = max(8, round(scale / 60)), max(6, round(scale / 110))
    bar_w, bar_h = max(90, round(w / 5)), max(6, round(scale / 110))
    draw = ImageDraw.Draw(img)
    name, left, right = plain(name), plain(legend.left), plain(legend.right)
    nb, lb, rb = (draw.textbbox((0, 0), t, font=font) for t in (name, left, right))
    text_h = max(b[3] - b[1] for b in (nb, lb, rb))
    bar_w = max(bar_w, nb[2] - nb[0], lb[2] - lb[0] + rb[2] - rb[0] + pad * 2)
    box_w, box_h = bar_w + pad * 2, text_h * 2 + bar_h + pad * 4
    x0, y0 = w - margin - box_w, margin

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=pad, fill=(10, 12, 16, 190))
    out = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(out)
    x, y = x0 + pad, y0 + pad
    draw.text((x - nb[0], y - nb[1]), name, font=font, fill=(235, 238, 244))
    y += text_h + pad
    bar = ramp(legend.stops, np.linspace(0, 1, bar_w)[None, :].repeat(bar_h, 0)).astype(np.uint8)
    out.paste(Image.fromarray(bar, "RGB"), (x, y))
    y += bar_h + pad
    draw.text((x - lb[0], y - lb[1]), left, font=font, fill=(200, 208, 220))
    draw.text((x + bar_w - (rb[2] - rb[0]) - rb[0], y - rb[1]), right, font=font, fill=(200, 208, 220))
    return out


def stamp(img: Image.Image, label: str, credit: str) -> Image.Image:
    """Write the date and the credit on a frame. Returns the corner with the date as a strip of two
    pictures side by side: the corner without the date, and the date alone on a clear background.
    A fade uses it to mix two frames without their dates showing through each other."""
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

    if margin + label_w + margin * 2 + credit_w + margin <= w:
        credit_xy = (w - margin - credit_w - cb[0], h - margin - credit_h - cb[1])
    else:  # no room beside the date: put the credit on a line above it
        credit_xy = (margin - cb[0], h - margin - label_h - margin // 2 - credit_h - cb[1])
    draw.text(credit_xy, credit, font=small, stroke_width=1, **style)

    # The corner is as wide as the widest label of this kind, so it is the same for every frame of a run.
    widest = "".join("0" if c.isdigit() else "M" if c.isalpha() else c for c in label)
    room = max(label_w, math.ceil(draw.textlength(widest, font=big)) + 4)
    corner = (min(w, margin * 2 + room), min(h, margin * 2 + math.ceil(big.size * 1.3)))
    date = Image.new("RGBA", corner, (0, 0, 0, 0))
    ImageDraw.Draw(date).text((margin - lb[0], corner[1] - margin - label_h - lb[1]), label, font=big, stroke_width=2,
                              **style)
    strip = Image.new("RGBA", (corner[0] * 2, corner[1]))
    strip.paste(img.crop((0, h - corner[1], corner[0], h)), (0, 0))
    strip.paste(date, (corner[0], 0))
    img.paste(date, (0, h - corner[1]), date)
    return strip


def thumbnail(img: Image.Image, width: int = 320) -> Image.Image:
    if img.width <= width:
        return img.copy()
    return img.resize((width, max(1, round(img.height * width / img.width))), Image.Resampling.LANCZOS)


def title_card(base: Image.Image, title: str, subtitle: str, credit: str) -> Image.Image:
    """The opening card: the first frame blurred and darkened, with the title over it.

    The imagery still shows through, so the credit stays on it too.
    """
    w, h = base.size
    scale = math.sqrt(w * h)
    img = base.convert("RGB").filter(ImageFilter.GaussianBlur(max(4, scale / 90)))
    img = Image.blend(img, Image.new("RGB", img.size, (8, 10, 14)), 0.6)
    draw = ImageDraw.Draw(img)

    path = system_font()
    if path is None:
        title, subtitle = plain(title), plain(subtitle)

    def face(size: int):
        return ImageFont.truetype(path, size) if path else _font(size)

    def fit(text: str, size: int, max_w: float):
        font = face(size)
        while size > 10 and draw.textlength(text, font=font) > max_w:
            size = int(size * 0.92)
            font = face(size)
        return font

    title_font = fit(title, round(scale / 13), w * 0.88)
    sub_font = fit(subtitle, round(scale / 30), w * 0.88)
    tb = draw.textbbox((0, 0), title, font=title_font) if title else (0, 0, 0, 0)
    sb = draw.textbbox((0, 0), subtitle, font=sub_font) if subtitle else (0, 0, 0, 0)
    gap = round(scale / 40) if title and subtitle else 0
    block = (tb[3] - tb[1]) + gap + (sb[3] - sb[1])
    y = (h - block) / 2
    if title:
        draw.text(((w - (tb[2] - tb[0])) / 2 - tb[0], y - tb[1]), title, font=title_font, fill=(255, 255, 255))
        y += tb[3] - tb[1] + gap
    if subtitle:
        draw.text(((w - (sb[2] - sb[0])) / 2 - sb[0], y - sb[1]), subtitle, font=sub_font, fill=(200, 208, 220))

    small = _font(max(10, round(scale / 52)))
    margin = max(8, round(scale / 60))
    cb = draw.textbbox((0, 0), credit, font=small, stroke_width=1)
    draw.text((w - margin - (cb[2] - cb[0]) - cb[0], h - margin - (cb[3] - cb[1]) - cb[1]), credit, font=small,
              stroke_width=1, fill=(255, 255, 255), stroke_fill=(0, 0, 0))
    return img
