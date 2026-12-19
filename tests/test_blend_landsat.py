"""Monthly and yearly blends, and the Landsat engine's conversions (no network)."""

from datetime import UTC, date, datetime
from types import SimpleNamespace

import numpy as np
from fakes import AREA, make_pass, make_run, make_scene

from satlapse import blend
from satlapse.clouds import screen
from satlapse.sources.base import (
    CIRRUS,
    CLOUD_HIGH,
    CLOUD_MEDIUM,
    NO_DATA,
    SHADOW,
    UNCLASSIFIED,
    VEGETATION,
    WATER,
    Pass,
)
from satlapse.sources.landsat import Landsat, group_passes, platform_name, quality_from_qa, striped, to_common

SHAPE = (40, 60)


# ---------------------------------------------------------------- blends

def test_periods():
    assert blend.period_of(date(2025, 6, 19), "monthly") == blend.Period("2025-06", "Jun 2025", date(2025, 6, 1))
    assert blend.period_of(date(2025, 6, 19), "yearly") == blend.Period("2025", "2025", date(2025, 1, 1))
    passes = [make_pass("2025-01-05"), make_pass("2025-03-02"), make_pass("2024-12-30")]
    assert [(p.key, [x.id for x in ps]) for p, ps in blend.group(passes, "yearly")] == [
        ("2024", ["20241230-S2A"]), ("2025", ["20250105-S2A", "20250302-S2A"])]


def test_two_half_cloudy_passes_make_a_clear_blend():
    top = make_scene(make_pass("2025-06-01"), SHAPE, "cloudy")  # cloud over the top half
    bottom = make_scene(make_pass("2025-06-11", platform="Sentinel-2B"), SHAPE, "cloudy-bottom")
    top.bands["red"][:] = top.bands["blue"][:] = 1000
    bottom.bands["red"][:] = bottom.bands["blue"][:] = 3000
    assert not screen(top.quality).keep and not screen(bottom.quality).keep

    b = blend.blend([top, bottom], "2025-06")
    assert screen(b.quality).keep
    # each half comes from the pass that saw it clearly
    assert (b.bands["red"][:20] == 3000).all() and (b.bands["red"][20:] == 1000).all()
    assert b.platform == "Sentinel-2" and b.pass_id == "2025-06"


def test_one_whole_observation_per_pixel_and_cloud_fill():
    scenes = []
    for i, v in enumerate((1000, 2000, 9000, 3000)):
        s = make_scene(make_pass(f"2025-06-0{i + 1}"), SHAPE)
        for b in s.bands:
            s.bands[b][:] = v + (5 if b == "nir" else 0)
        scenes.append(s)
    scenes[2].quality[:] = CLOUD_HIGH  # the bright one is a cloud: not used where others are clear
    b = blend.blend(scenes, "x")
    # the clear passes' blue median is 2000: every band of the pixel comes from that pass
    assert (b.bands["red"] == 2000).all() and (b.bands["nir"] == 2005).all()

    # where nothing was clear, the dim flagged value is a likely false flag; bright ones are clouds
    for s in scenes:
        s.quality[:5] = CLOUD_HIGH
    b = blend.blend(scenes, "x")
    assert (b.bands["red"][:5] == 1000).all() and (b.quality[:5] == UNCLASSIFIED).all()
    assert (b.quality[5:] == VEGETATION).all()


def test_cloud_flags_on_the_same_dim_spot_every_pass_are_false_flags():
    def scenes(n, value, flag=CLOUD_HIGH, edge=False):
        out = []
        for i in range(n):
            s = make_scene(make_pass(f"2025-06-0{i + 1}"), SHAPE)
            for b in s.bands:
                s.bands[b][:] = 900
            s.quality[:4, :4] = flag if not edge or i % 2 else CIRRUS  # a "roof", or its cloud-edge ring
            s.bands["blue"][:4, :4] = value + i
            out.append(s)
        return out

    roof = blend.blend(scenes(3, 1200), "x")  # dim: a bright roof, not a cloud
    assert (roof.quality[:4, :4] == UNCLASSIFIED).all() and screen(roof.quality, "strict").keep
    assert (blend.blend(scenes(4, 1200, edge=True), "x").quality[:4, :4] == UNCLASSIFIED).all()
    cloud = blend.blend(scenes(3, 6000), "x")  # bright on every pass: a real cloud stays a cloud
    assert (cloud.quality[:4, :4] == CLOUD_HIGH).all()
    two = blend.blend(scenes(2, 1200), "x")  # two passes are not enough to tell
    assert (two.quality[:4, :4] == CLOUD_HIGH).all()


def test_a_missed_cloud_does_not_beat_a_roof_flagged_as_cloud():
    # a white roof called cloud on 3 passes; on the 4th, a real cloud the mask missed is called clear
    scenes = []
    for i, (flag, blue) in enumerate([(CLOUD_HIGH, 1690), (CLOUD_HIGH, 1630), (CIRRUS, 1320), (VEGETATION, 1990)]):
        s = make_scene(make_pass(f"1999-06-0{i + 1}"), SHAPE)
        s.quality[:4, :4] = flag
        s.bands["blue"][:4, :4] = blue
        s.bands["red"][:4, :4] = i
        scenes.append(s)
    b = blend.blend(scenes, "x")
    assert set(np.unique(b.bands["red"][:4, :4])) <= {0, 1}  # one of the roof values, not the cloud
    assert (b.quality[:4, :4] == UNCLASSIFIED).all()

    for s in scenes[:3]:
        s.quality[:4, :4] = SHADOW  # shadows are never used as false flags
    shadow = blend.blend(scenes, "x")
    assert (shadow.bands["red"][:4, :4] == 3).all()


def test_pixels_nobody_saw_stay_empty():
    s = make_scene(make_pass("2025-06-01"), SHAPE, "edge")
    b = blend.blend([s], "x")
    assert (b.quality[:, :20] == NO_DATA).all() and (b.bands["red"][:, :20] == 0).all()


def test_pick_prefers_clear_passes_and_caps_the_count():
    q = {f"p{i}": np.full(SHAPE, VEGETATION, np.uint8) for i in range(20)}
    q["p0"][:30] = CLOUD_HIGH
    q["empty"] = np.zeros(SHAPE, np.uint8)
    chosen = blend.pick(q)
    assert len(chosen) == blend.MAX_PASSES and "p0" not in chosen and "empty" not in chosen
    assert blend.pick({"cloudy": np.full(SHAPE, CLOUD_HIGH, np.uint8)}) == ["cloudy"]


def test_platform_names():
    def s(name):
        return SimpleNamespace(platform=name)
    assert blend.platforms([s("Landsat 7"), s("Landsat 5"), s("Landsat 5")]) == "Landsat 5 + 7"
    assert blend.platforms([s("Sentinel-2A"), s("Sentinel-2B")]) == "Sentinel-2"
    assert blend.platforms([s("Landsat 8")]) == "Landsat 8"


def test_monthly_run(tmp_path):
    passes = [make_pass("2026-01-05", kind="cloudy"), make_pass("2026-01-15", platform="Sentinel-2B", kind="cloudy-bottom"),
              make_pass("2026-02-03", kind="cloudy"), make_pass("2026-02-13", kind="cloudy"),
              make_pass("2026-03-01")]
    store, run = make_run(tmp_path, passes, mode="monthly", start=date(2026, 1, 1), end=date(2026, 3, 31))
    frames = {f["id"]: f for f in run["frames"]}
    assert list(frames) == ["2026-01", "2026-02", "2026-03"]
    jan, feb, mar = frames.values()
    assert jan["keep"] and jan["reason"] == "Blend of 2 passes" and jan["label"] == "Jan 2026"
    assert jan["blended"] == ["20260105-S2A", "20260115-S2B"] and jan["date"] == "2026-01-01"
    assert not feb["keep"] and feb["reason"].endswith("even blending 2 passes") and feb["why"] == "cloud"
    assert mar["keep"] and mar["reason"] == "Blend of 1 pass" and mar["passes"] == 1
    assert (tmp_path / "runs" / run["id"] / "frames" / "2026-01.png").is_file()
    assert run["stats"]["kept"] == 2 and run["stats"]["passes"] == 5


# ---------------------------------------------------------------- Landsat

def test_landsat_names_and_stripes():
    assert platform_name("landsat-8") == ("Landsat 8", "L8")
    assert platform_name(None) == ("Landsat", "L")

    def p(platform, day):
        return Pass(id="x", source="landsat", acquired=datetime(*day, tzinfo=UTC), platform=platform, scene_cloud=0)
    assert striped(p("Landsat 7", (2010, 1, 1))) and not striped(p("Landsat 7", (2002, 1, 1)))
    assert not striped(p("Landsat 8", (2020, 1, 1)))
    assert "scan-line" in Landsat().gap_reason(p("Landsat 7", (2012, 10, 1)))


def test_landsat_passes_group_by_day_and_satellite():
    def item(day, platform, cloud):
        return SimpleNamespace(datetime=datetime(*day, 8, 0, tzinfo=UTC),
                               properties={"platform": platform, "eo:cloud_cover": cloud})
    passes = group_passes([item((2025, 6, 23), "landsat-8", 10), item((2025, 6, 23), "landsat-8", 30),
                           item((2025, 7, 1), "landsat-9", 5)])
    assert [(p.id, p.platform, p.scene_cloud, len(p.items)) for p in passes] == [
        ("20250623-L8", "Landsat 8", 20.0, 2), ("20250701-L9", "Landsat 9", 5.0, 1)]
    assert passes[0].items[0][1].properties["eo:cloud_cover"] == 10  # clearest scene first


def test_landsat_quality_flags():
    qa = np.array([[1, 0b1000000, 0b10000000, 0b100, 0b10, 0b10000, 0b1000, 0b1000 | (3 << 8)]], np.uint16)
    assert quality_from_qa(qa).tolist() == [[NO_DATA, VEGETATION, WATER, CIRRUS, CIRRUS, SHADOW,
                                             CLOUD_MEDIUM, CLOUD_HIGH]]


def test_landsat_reflectance_scale():
    raw = {b: np.array([[0, 7273, 10909, 43636]], np.uint16) for b in ("blue", "green", "red", "nir", "swir16", "swir22")}
    qa = np.array([[0, 0b1000000, 0b1000000, 1]], np.uint16)
    bands, quality = to_common(raw, qa)
    # value * 0.0000275 - 0.2: 7273 -> 0.0 (clipped to 1), 10909 -> 0.1 (1000)
    assert bands["red"].tolist() == [[0, 1, 1000, 0]]
    assert quality.tolist() == [[NO_DATA, VEGETATION, VEGETATION, NO_DATA]]


def test_landsat_download_size_is_small():
    from satlapse.area import Area
    assert 0 < Landsat().pass_megabytes(Area(**AREA).grid(30)) < 2


def test_blends_download_only_the_clearest_passes_of_each_period():
    passes = [make_pass(f"2025-01-{d:02d}", cloud=c) for d, c in [(2, 50), (5, 3), (9, 20), (12, 1)]]
    passes.append(make_pass("2025-02-01", cloud=90))
    chosen = blend.select(passes, "monthly", per_period=2)
    assert [p.id for p in chosen] == ["20250105-S2A", "20250112-S2A", "20250201-S2A"]


def test_blends_leave_out_striped_passes_when_enough_whole_ones_are_clear():
    def item(day, platform, cloud):
        return SimpleNamespace(datetime=datetime(2015, 1, day, 8, 0, tzinfo=UTC),
                               properties={"platform": platform, "eo:cloud_cover": cloud})
    striped_ = [item(1, "landsat-7", 0), item(17, "landsat-7", 0)]
    whole = [item(2, "landsat-8", 5), item(9, "landsat-8", 10), item(18, "landsat-8", 25)]

    def used(items):
        return [p.platform for p in blend.select(group_passes(items), "yearly")]
    assert used(striped_ + whole) == ["Landsat 8"] * 3
    assert used(striped_ + whole[:2]).count("Landsat 7") == 2  # too few whole passes: stripes help fill in
    cloudy = item(18, "landsat-8", 60)
    assert "Landsat 7" in used([*striped_, *whole[:2], cloudy])
