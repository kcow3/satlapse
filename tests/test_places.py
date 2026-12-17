import json

import pytest
from pydantic import ValidationError

from satlapse.places import MAX_PLACES, Place, PlaceStore


def place(name="Union Buildings, Pretoria", **kw):
    return Place.model_validate({"name": name, "area": {"lat": -25.74, "lon": 28.2119, "width_km": 3, "aspect": "16:9"}, **kw})


def test_missing_file_means_no_places(tmp_path):
    assert PlaceStore(tmp_path / "places.json").load() == []


def test_round_trip(tmp_path):
    store = PlaceStore(tmp_path / "sub" / "places.json")
    store.save([place(), place("Hartbeespoort Dam", source="landsat", mode="yearly")])
    loaded = store.load()
    assert [p.name for p in loaded] == ["Union Buildings, Pretoria", "Hartbeespoort Dam"]
    assert loaded[1].source == "landsat"
    assert not list((tmp_path / "sub").glob("*.tmp"))  # atomic write leaves no temp file


def test_names_are_tidied_and_required():
    assert place("  Union   Buildings ").name == "Union Buildings"
    with pytest.raises(ValidationError):
        place("   ")


def test_unknown_source_refused():
    with pytest.raises(ValidationError, match="Unknown imagery source"):
        place(source="hubble")


def test_corrupt_file_is_ignored_not_fatal(tmp_path):
    f = tmp_path / "places.json"
    f.write_text("{not json", encoding="utf-8")
    assert PlaceStore(f).load() == []
    f.write_text(json.dumps([{"name": "x"}]), encoding="utf-8")
    assert PlaceStore(f).load() == []


def test_limit(tmp_path):
    with pytest.raises(ValueError, match=str(MAX_PLACES)):
        PlaceStore(tmp_path / "p.json").save([place()] * (MAX_PLACES + 1))
