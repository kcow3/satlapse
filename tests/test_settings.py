from pathlib import Path

import pytest

from satlapse.settings import DEFAULT_SATELLITE_TILES, Settings


def test_defaults_are_local_and_licence_clean():
    s = Settings.from_env({})
    assert s.host == "127.0.0.1"
    assert s.port == 8000
    assert s.data_dir == Path.cwd() / "data"
    # Only the 2016 EOX layer is CC BY 4.0; later years are non-commercial.
    assert "s2cloudless_3857" in DEFAULT_SATELLITE_TILES
    assert "s2cloudless-20" not in DEFAULT_SATELLITE_TILES


def test_env_overrides(tmp_path):
    s = Settings.from_env({"SATLAPSE_DATA_DIR": str(tmp_path), "SATLAPSE_PORT": "8123",
                           "SATLAPSE_NOMINATIM_URL": "http://example.invalid/search"})
    assert s.data_dir == tmp_path
    assert s.port == 8123
    assert s.nominatim_url == "http://example.invalid/search"
    assert s.places_file == tmp_path / "places.json"


@pytest.mark.parametrize("port", ["abc", "0", "70000"])
def test_bad_port_is_a_clear_error(port):
    with pytest.raises(ValueError, match="SATLAPSE_PORT"):
        Settings.from_env({"SATLAPSE_PORT": port})


def test_explicit_overrides_win(tmp_path):
    s = Settings.from_env({"SATLAPSE_PORT": "8123"}, port=9000, data_dir=tmp_path)
    assert s.port == 9000
    assert s.data_dir == tmp_path
