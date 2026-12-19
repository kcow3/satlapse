"""Export sequence, title card, and the GIF / WebP / ZIP / MP4 writers."""

import subprocess
import zipfile

import pytest
from fakes import make_run
from PIL import Image

from satlapse import exporters
from satlapse.compose import ExportError, export_name, length_seconds, output_size, pictures, plan
from satlapse.models import ExportConfig
from satlapse.pipeline import Cancelled
from satlapse.render import plain, system_font, title_card
from satlapse.settings import find_ffmpeg

CREDIT = "Contains modified Copernicus Sentinel data 2026"
never = lambda: False  # noqa: E731


@pytest.mark.parametrize(("aspect", "size", "expected"), [
    ("16:9", "1080", (1920, 1080)), ("16:9", "720", (1280, 720)), ("1:1", "1080", (1080, 1080)),
    ("9:16", "720", (720, 1280)), ("16:9", "orig", (1200, 676)), ("16:9", "orig", (1200, 676)),
])
def test_output_size(aspect, size, expected):
    assert output_size(aspect, (1200, 677) if size == "orig" else (1, 1), size) == expected


def test_plan_timing():
    shots = plan(3, ExportConfig(fps=4))
    assert [(s.kind, s.index, s.ms) for s in shots] == [("frame", 0, 250), ("frame", 1, 250), ("frame", 2, 1250)]
    assert length_seconds(shots) == 1.75
    assert plan(3, ExportConfig(fps=4, hold=False))[-1].ms == 250

    titled = plan(2, ExportConfig(fps=2, title_card=True, title="x"))
    assert titled[0].kind == "title" and titled[0].ms == 1500


def test_crossfade_keeps_the_same_length():
    plain_ = plan(5, ExportConfig(fps=2))
    faded = plan(5, ExportConfig(fps=2, crossfade=True), fade_step_ms=60)
    assert length_seconds(faded) == length_seconds(plain_)
    mp4 = plan(59, ExportConfig(fps=4, crossfade=True, title_card=True), fade_step_ms=33)
    assert sum(s.ms for s in mp4) == 1500 + 59 * 250 + 1000
    blends = [s for s in faded if s.kind == "blend"]
    assert len(blends) == 4 * 4  # 275 ms of fade in 60 ms steps, between each of the 4 pairs
    assert all(0 < s.alpha < 1 for s in blends)
    assert faded[-1].kind == "frame"  # no fade after the last frame


def test_no_frames_is_a_readable_error():
    with pytest.raises(ExportError, match="Tick at least one frame"):
        plan(0, ExportConfig())


def test_export_names():
    assert export_name("Union Buildings, Pretoria", "2025-12-18", "2026-12-18", "mp4", set()) == "union-buildings-pretoria-2025-2026.mp4"
    assert export_name("Dam", "2026-01-01", "2026-06-30", "gif", {"dam-2026.gif"}) == "dam-2026-2.gif"
    assert export_name("!!!", "2026-01-01", "2026-06-30", "zip", set()) == "satlapse-2026.zip"


def test_pictures_are_made_at_the_export_size(tmp_path):
    paths = []
    for i, colour in enumerate([(200, 0, 0), (0, 0, 200)]):
        paths.append(tmp_path / f"{i}.png")
        Image.new("RGB", (120, 68), colour).save(paths[-1])
    cfg = ExportConfig(fps=1, crossfade=True, title_card=True, title="Dam")
    shots = plan(2, cfg, fade_step_ms=60)
    out = list(pictures(paths, shots, (64, 36), cfg, CREDIT))
    assert len(out) == len(shots)
    assert all(img.size == (64, 36) for img, _ in out)
    mid = out[1 + 1 + len([s for s in shots if s.kind == "blend"]) // 2][0].getpixel((32, 18))
    assert mid[0] > 20 and mid[2] > 20  # halfway through the fade: both colours


def test_title_card_text():
    img = title_card(Image.new("RGB", (640, 360), (90, 120, 60)), "São Paulo", "Dec 2025 – Dec 2026", CREDIT)
    assert img.size == (640, 360)
    assert plain("São Paulo – “x” …") == 'Sao Paulo - "x" ...'
    assert system_font() is None or isinstance(system_font(), str)


def test_memory_guard():
    exporters.check_memory("webp", 50, (1920, 1080))
    with pytest.raises(ExportError, match="too big"):
        exporters.check_memory("webp", 400, (1920, 1080))


def _stream(n=3, size=(80, 45)):
    return ((Image.new("RGB", size, (i * 60, 100, 50)), 250) for i in range(n))


@pytest.mark.parametrize("fmt", ["gif", "webp"])
def test_animations(tmp_path, fmt):
    path = tmp_path / f"a.{fmt}"
    done = []
    (exporters.write_gif if fmt == "gif" else exporters.write_webp)(_stream(), path, done.append, never)
    with Image.open(path) as im:
        assert im.n_frames == 3 and im.size == (80, 45)
    assert done == [1, 2, 3]
    assert not list(tmp_path.glob("*.part"))


def test_cancel_leaves_nothing(tmp_path):
    with pytest.raises(Cancelled):
        exporters.write_webp(_stream(), tmp_path / "a.webp", lambda n: None, lambda: True)
    calls = iter([False, True])
    with pytest.raises(Cancelled):  # after the first picture is on disk
        exporters.write_pictures(_stream(), tmp_path / ".mp4", lambda n: None, lambda: next(calls))
    assert not list(tmp_path.iterdir())


def test_zip(tmp_path):
    src = tmp_path / "f.png"
    Image.new("RGB", (8, 8)).save(src)
    exporters.write_zip([("001_2026-01-05.png", src)], "credits", tmp_path / "f.zip", lambda n: None, never)
    with zipfile.ZipFile(tmp_path / "f.zip") as z:
        assert z.namelist() == ["CREDITS.txt", "001_2026-01-05.png"]


def test_concat_list_repeats_the_last_picture():
    text = exporters.concat_list([("00001.jpg", 1500), ("00002.jpg", 250)])
    assert text.splitlines() == ["ffconcat version 1.0", "file '00001.jpg'", "duration 1.500", "file '00002.jpg'",
                                 "duration 0.250", "file '00002.jpg'"]


@pytest.mark.skipif(find_ffmpeg() is None, reason="FFmpeg is not installed")
def test_ffmpeg_mp4(tmp_path):
    work = tmp_path / "work"
    listing = exporters.write_pictures(_stream(4, (64, 36)), work, lambda n: None, never)
    exporters.write_mp4_ffmpeg(find_ffmpeg(), work, listing, tmp_path / "v.mp4")
    probe = subprocess.run([find_ffmpeg(), "-v", "error", "-i", str(tmp_path / "v.mp4"), "-f", "null", "-"],
                           capture_output=True, text=True, check=False)
    assert probe.returncode == 0
    assert (tmp_path / "v.mp4").read_bytes()[4:8] == b"ftyp"


def test_find_ffmpeg_from_the_environment(tmp_path):
    exe = tmp_path / "ffmpeg.exe"
    exe.write_bytes(b"")
    assert find_ffmpeg({"SATLAPSE_FFMPEG": str(exe)}) == str(exe)
    assert find_ffmpeg({"SATLAPSE_FFMPEG": str(tmp_path / "missing.exe")}) is None


def test_export_job_for_a_real_run(tmp_path):
    from satlapse.jobs import JobRunner, export_work

    store, run = make_run(tmp_path)
    jobs = JobRunner()
    for cfg in [ExportConfig(format="webp", size="720"), ExportConfig(format="zip"), ExportConfig(format="mp4")]:
        job = jobs.start("export", "x", export_work(store, run["id"], cfg), run_id=run["id"])
        jobs.wait(60)
        assert job.status == "done", job.error
    names = [e["name"] for e in store.exports(run["id"])]
    assert sorted(names) == ["union-buildings-2026.webp", "union-buildings-2026.zip"]
    assert len(job.result["pictures"]) == 2 and job.result["pictures"][0]["url"].endswith("/exports/.mp4/00001.jpg")
    with zipfile.ZipFile(store.path(run["id"]) / "exports" / "union-buildings-2026.zip") as z:
        assert z.namelist() == ["CREDITS.txt", "001_2026-01-05.png", "002_2026-01-20.png"]
        assert "Copernicus Sentinel data 2026" in z.read("CREDITS.txt").decode()
