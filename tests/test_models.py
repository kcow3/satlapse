from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from satlapse.models import RunConfig, readable_errors

AREA = {"lat": -25.74, "lon": 28.2119, "width_km": 3}


def run(**kw):
    return RunConfig(**{"area": AREA, "start": date(2026, 1, 1), "end": date(2026, 6, 30), **kw})


def test_defaults_and_title():
    r = run()
    assert (r.source, r.mode, r.view, r.strict, r.months) == ("sentinel-2", "dates", "natural", "balanced", [])
    assert r.title == "Area at -25.7400, 28.2119"
    assert run(name="  Union   Buildings ").title == "Union Buildings"


def test_months_are_tidied():
    assert run(months=[8, 6, 7, 6]).months == [6, 7, 8]
    assert run(months=list(range(1, 13))).months == []
    assert run(months=[6]).in_season(date(2026, 6, 3)) and not run(months=[6]).in_season(date(2026, 7, 3))


@pytest.mark.parametrize(("kw", "message"), [
    ({"start": date(2026, 7, 1)}, "start date is after the end date"),
    ({"start": date(2015, 1, 1)}, "Sentinel-2 data starts in 2017"),
    ({"start": date(2020, 1, 1)}, "limited to 3 years"),
    ({"end": date.today() + timedelta(days=2)}, "in the future"),
    ({"source": "hubble"}, "Unknown imagery source"),
    ({"view": "x-ray"}, "Unknown view"),
    ({"months": [13]}, "Months are numbered"),
])
def test_readable_validation(kw, message):
    with pytest.raises(ValidationError) as e:
        run(**kw)
    assert message in readable_errors(e.value.errors())


def test_landsat_allows_decades():
    assert run(source="landsat", start=date(1984, 1, 1)).source == "landsat"
