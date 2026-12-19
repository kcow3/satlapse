"""Writing exports: animated GIF and WebP (Pillow), a ZIP of the frames, and MP4.

MP4 is normally encoded by the browser (WebCodecs); the server only prepares its pictures.
If FFmpeg is installed, the server can encode MP4 itself. FFmpeg is run as a separate
program found on PATH or through SATLAPSE_FFMPEG, and is never bundled with satlapse.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from collections.abc import Callable, Iterable
from pathlib import Path

from PIL import Image

from satlapse.compose import ExportError
from satlapse.files import replace
from satlapse.pipeline import Cancelled

Progress = Callable[[int], None]  # pictures done so far
Cancel = Callable[[], bool]

# GIF and WebP keep every picture in memory while writing. Refuse what would not fit.
MEMORY_LIMIT = 1_200_000_000
BYTES_PER_PIXEL = {"gif": 2, "webp": 3}


def check_memory(fmt: str, pictures: int, size: tuple[int, int]) -> None:
    need = pictures * size[0] * size[1] * BYTES_PER_PIXEL[fmt]
    if need > MEMORY_LIMIT:
        raise ExportError(f"This {fmt.upper()} would be too big to make ({pictures} pictures at {size[0]} × {size[1]}). "
                          "Pick a smaller size, turn off smooth transitions, or export MP4.")


def _replace(tmp: Path, path: Path) -> None:
    replace(tmp, path)


def _collect(pictures: Iterable[tuple[Image.Image, int]], convert: Callable[[Image.Image], Image.Image],
             progress: Progress, cancel: Cancel) -> tuple[list[Image.Image], list[int]]:
    images, durations = [], []
    for n, (img, ms) in enumerate(pictures, 1):
        if cancel():
            raise Cancelled
        images.append(convert(img))
        durations.append(ms)
        progress(n)
    return images, durations


def write_gif(pictures: Iterable[tuple[Image.Image, int]], path: Path, progress: Progress, cancel: Cancel) -> None:
    def to_palette(img: Image.Image) -> Image.Image:
        return img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)

    images, durations = _collect(pictures, to_palette, progress, cancel)
    # GIF counts time in hundredths of a second, and players slow down anything under 0.02 s.
    durations = [max(20, round(ms / 10) * 10) for ms in durations]
    tmp = path.with_name(path.name + ".part")
    images[0].save(tmp, format="GIF", save_all=True, append_images=images[1:], duration=durations, loop=0, disposal=1)
    _replace(tmp, path)


def write_webp(pictures: Iterable[tuple[Image.Image, int]], path: Path, progress: Progress, cancel: Cancel) -> None:
    images, durations = _collect(pictures, lambda img: img.copy(), progress, cancel)
    tmp = path.with_name(path.name + ".part")
    images[0].save(tmp, format="WEBP", save_all=True, append_images=images[1:], duration=durations, loop=0,
                   quality=82, method=4)
    _replace(tmp, path)


def write_zip(frames: list[tuple[str, Path]], credit_text: str, path: Path, progress: Progress, cancel: Cancel) -> None:
    """The frames as PNGs, numbered in order, with a note on the imagery credit."""
    tmp = path.with_name(path.name + ".part")
    with zipfile.ZipFile(tmp, "w") as z:
        z.writestr("CREDITS.txt", credit_text, compress_type=zipfile.ZIP_DEFLATED)
        for n, (name, src) in enumerate(frames, 1):
            if cancel():
                z.close()
                tmp.unlink(missing_ok=True)
                raise Cancelled
            z.write(src, name, compress_type=zipfile.ZIP_STORED)  # PNGs are already compressed
            progress(n)
    _replace(tmp, path)


def write_pictures(pictures: Iterable[tuple[Image.Image, int]], folder: Path, progress: Progress,
                   cancel: Cancel) -> list[tuple[str, int]]:
    """Pictures as numbered JPEGs, for an MP4 encoder: [(file name, milliseconds)]."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    out = []
    try:
        for n, (img, ms) in enumerate(pictures, 1):
            if cancel():
                raise Cancelled
            name = f"{n:05d}.jpg"
            img.save(folder / name, quality=92, subsampling=0)
            out.append((name, ms))
            progress(n)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return out


def concat_list(pictures: list[tuple[str, int]]) -> str:
    """FFmpeg's concat format, which gives each picture its own duration."""
    lines = ["ffconcat version 1.0"]
    for name, ms in pictures:
        lines += [f"file '{name}'", f"duration {ms / 1000:.3f}"]
    lines.append(f"file '{pictures[-1][0]}'")  # the last picture is listed twice, or its duration is lost
    return "\n".join(lines) + "\n"


def ffmpeg_command(ffmpeg: str, listing: Path, out: Path) -> list[str]:
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
            "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
            "-movflags", "+faststart", str(out)]


def write_mp4_ffmpeg(ffmpeg: str, folder: Path, pictures: list[tuple[str, int]], path: Path) -> None:
    listing = folder / "list.ffconcat"
    listing.write_text(concat_list(pictures), encoding="utf-8")
    tmp = path.with_name(path.stem + ".part.mp4")
    try:
        result = subprocess.run(ffmpeg_command(ffmpeg, listing, tmp), capture_output=True, text=True, timeout=1800,
                                check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ExportError(f"FFmpeg could not make the MP4: {e}") from None
    if result.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        tail = (result.stderr or "").strip().splitlines()[-1:] or ["no details"]
        raise ExportError(f"FFmpeg could not make the MP4: {tail[0]}")
    _replace(tmp, path)
