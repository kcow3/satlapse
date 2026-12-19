import logging
import socket

from satlapse import cli
from satlapse.settings import Settings


def test_busy_port_gives_a_helpful_message(capsys, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        code = cli.serve(Settings(data_dir=tmp_path, port=port), open_browser=False)
    assert code == 1
    assert f"--port {port + 1}" in capsys.readouterr().out


def test_bad_env_port_exits_2(monkeypatch, capsys):
    monkeypatch.setenv("SATLAPSE_PORT", "nope")
    assert cli.main(["--no-browser"]) == 2
    assert "SATLAPSE_PORT" in capsys.readouterr().out


def test_build_config_defaults_and_overrides(tmp_path):
    from datetime import date

    from satlapse.places import Place, PlaceStore

    settings = Settings(data_dir=tmp_path)
    args = cli.build_parser().parse_args(["estimate"])
    c = cli.build_config(args, settings)
    assert c.name == "Union Buildings, Pretoria" and c.area.width_km == 3
    assert (c.end - c.start).days == 365

    PlaceStore(settings.places_file).save([Place.model_validate(
        {"name": "Hartbeespoort Dam", "area": {"lat": -25.75, "lon": 27.87, "width_km": 14}})])
    args = cli.build_parser().parse_args(["run", "--place", "hartbeespoort dam", "--months", "6,7,8",
                                          "--start", "2026-01-01", "--end", "2026-11-30", "--aspect", "1:1"])
    c = cli.build_config(args, settings)
    assert c.name == "Hartbeespoort Dam" and c.area.aspect == "1:1" and c.area.width_km == 14
    assert c.months == [6, 7, 8] and c.start == date(2026, 1, 1)
    assert c.mode == "dates"

    args = cli.build_parser().parse_args(["run", "--source", "landsat", "--start", "1990-01-01"])
    assert cli.build_config(args, settings).mode == "yearly"  # Landsat's usual frames
    args = cli.build_parser().parse_args(["run", "--source", "landsat", "--frames", "monthly", "--start", "1990-01-01"])
    assert cli.build_config(args, settings).mode == "monthly"
    args = cli.build_parser().parse_args(["run", "--view", "plants"])
    assert cli.build_config(args, settings).view == "plants"


def test_unknown_place_and_bad_dates_exit_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SATLAPSE_DATA_DIR", str(tmp_path))
    assert cli.main(["estimate", "--place", "Nowhere"]) == 2
    assert "No saved place called 'Nowhere'" in capsys.readouterr().out
    assert cli.main(["run", "--start", "2010-01-01"]) == 2
    assert "Sentinel-2 data starts in 2017" in capsys.readouterr().out


def test_estimate_and_run_commands(tmp_path, monkeypatch, capsys):
    from fakes import FakeSource, engines_for, make_pass

    import satlapse.catalog

    src = FakeSource([make_pass("2026-01-05", cloud=0.5), make_pass("2026-01-10", cloud=30, kind="cloudy")])
    real = satlapse.catalog.Catalog
    monkeypatch.setattr(satlapse.catalog, "Catalog", lambda: real(engines=engines_for(src)))
    monkeypatch.setenv("SATLAPSE_DATA_DIR", str(tmp_path))
    dates = ["--start", "2026-01-01", "--end", "2026-01-31"]

    assert cli.main(["estimate", *dates]) == 0
    assert "2 passes (0 already downloaded), about 1 clear frames" in capsys.readouterr().out
    assert cli.main(["run", *dates]) == 0
    out = capsys.readouterr().out
    assert "1 clear frames, 1 left out" in out
    assert len(list((tmp_path / "runs").glob("*/frames/*.png"))) == 2


def test_dropped_connections_are_not_logged_as_errors():
    def record(error):
        return logging.LogRecord("asyncio", logging.ERROR, "", 0, "x", None, (type(error), error, None) if error else None)

    assert not cli._not_a_hang_up(record(ConnectionResetError()))
    assert cli._not_a_hang_up(record(OSError())) and cli._not_a_hang_up(record(None))
