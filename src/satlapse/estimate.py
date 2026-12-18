"""The preview shown before anything is downloaded: passes, likely frames, download size, time.

Passes already in the cache are judged by the real cloud check on the box. The others are
guessed from the catalogue's cloud cover for the whole scene, which is only a rough guide
for a small box, so the preview says "about".
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from satlapse.blend import select
from satlapse.cache import SceneCache
from satlapse.catalog import Catalog
from satlapse.clouds import screen
from satlapse.models import RunConfig
from satlapse.pipeline import WORKERS, check_runnable
from satlapse.sources import NotAvailable

# Scene cloud cover (percent) under which a pass is likely clear over a small box. Calibrated on a
# real year (Pretoria, 60 passes): 8% predicted 42 clear passes where the cloud check kept 42.
LIKELY_CLEAR = {"relaxed": 15.0, "balanced": 8.0, "strict": 3.0}
SECONDS_PER_DOWNLOAD = 3.5  # one pass on one worker, unless the source says otherwise
SECONDS_PER_FRAME = 0.2
PARTLY_CLEAR = 3  # a blend can be clear from two passes this many times cloudier than "likely clear"
SOFT_PIXELS = 150
MANY_FRAMES = 300
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _msg(kind: str, text: str) -> dict:
    return {"kind": kind, "text": text}


def buckets(config: RunConfig, statuses: list[tuple[date, bool]]) -> list[dict]:
    """Passes per month (spans up to about 3 years) or per year, split into clear and cloudy."""
    by_year = (config.end - config.start).days > 3.2 * 365
    out: dict[str, dict] = {}
    y, m = config.start.year, 1 if by_year else config.start.month
    while (y, m) <= (config.end.year, config.end.month):
        key = f"{y}" if by_year else f"{y}-{m:02d}"
        out[key] = {"key": key, "label": key if by_year else f"{MONTHS[m - 1]} {y}", "clear": 0, "cloudy": 0}
        y, m = (y + 1, 1) if by_year or m == 12 else (y, m + 1)
    for d, clear in statuses:
        b = out.get(f"{d.year}" if by_year else f"{d.year}-{d.month:02d}")
        if b:
            b["clear" if clear else "cloudy"] += 1
    return list(out.values())


def estimate(config: RunConfig, catalog: Catalog, cache: SceneCache) -> dict:
    result = {"passes": 0, "used": 0, "cached": 0, "expected": 0, "unit": "clear frames", "download_mb": 0.0,
              "seconds": 0, "buckets": [], "messages": [], "runnable": False}
    try:
        engine = catalog.engine(config.source)
    except NotAvailable as e:
        result["messages"].append(_msg("err", str(e)))
        return result

    grid = config.area.grid(engine.info.resolution_m)
    found = catalog.passes(config.source, config.area, config.start, config.end, config.months)
    passes = found if config.mode == "dates" else select(found, config.mode)  # only these are downloaded

    statuses: list[tuple[date, bool]] = []
    partly: list[date] = []  # cloudy passes that could still help a blend
    cached = 0
    likely = LIKELY_CLEAR[config.strict]
    used = {p.id for p in passes}
    for p in found:  # the chart shows every pass; only the used ones are downloaded
        quality = cache.load_quality(config.source, grid, p.id) if cache.has(config.source, grid, p.id) else None
        if quality is not None:
            cached += p.id in used
            verdict = screen(quality, config.strict)
            clear, some = verdict.keep, verdict.bad < 0.5
        else:
            clear, some = p.scene_cloud <= likely, p.scene_cloud <= likely * PARTLY_CLEAR
        statuses.append((p.date, clear))
        if some and not clear:
            partly.append(p.date)

    if config.mode == "dates":
        expected, unit = len({d for d, c in statuses if c}), "clear frames"  # one frame per day
    else:
        fmt = "%Y-%m" if config.mode == "monthly" else "%Y"
        periods = {d.strftime(fmt) for d, c in statuses if c}
        two_partly = [k for k, n in Counter(d.strftime(fmt) for d in partly).items() if n >= 2]
        expected = len(periods | set(two_partly))
        unit = "months" if config.mode == "monthly" else "years"

    missing = len(passes) - cached
    result.update(
        passes=len(found), used=len(passes), cached=cached, expected=expected, unit=unit,
        download_mb=round(missing * engine.pass_megabytes(grid), 1),
        seconds=round(missing * getattr(engine, "seconds_per_pass", SECONDS_PER_DOWNLOAD) / WORKERS
                      + len(passes) * SECONDS_PER_FRAME),
        buckets=buckets(config, statuses),
    )

    msgs = result["messages"]
    if not found:
        msgs.append(_msg("warn", "No passes found for this box and time span. Try a longer span or all months."))
    elif expected < 3:
        msgs.append(_msg("warn", "Very few clear frames expected. Try a longer time span, all months, "
                                 "or a more relaxed cloud check."))
    if config.mode == "dates" and expected > MANY_FRAMES:
        msgs.append(_msg("warn", f"That's a lot of frames (about {expected}). \"One per month\" or "
                                 "\"One per year\" gives a smoother video."))
    if min(grid.width, grid.height) < SOFT_PIXELS:
        msgs.append(_msg("warn", f"Small area for {engine.info.resolution_m:g} m pixels: {grid.width} × "
                                 f"{grid.height} px will look soft when enlarged. A bigger box looks sharper."))
    try:
        check_runnable(config)
        result["runnable"] = bool(passes)
    except NotAvailable as e:
        msgs.append(_msg("info", str(e)))
    return result
