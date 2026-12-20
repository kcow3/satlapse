import httpx
import pytest

from satlapse.geocode import USER_AGENT, BadCoordinates, GeocodeError, Geocoder, parse_coords

SAMPLE = [
    {
        "name": "Union Buildings",
        "display_name": "Union Buildings, Government Avenue, Arcadia, Pretoria, City of Tshwane, Gauteng, 0083, South Africa",
        "lat": "-25.7402", "lon": "28.2122", "type": "yes", "category": "building",
        "boundingbox": ["-25.7420", "-25.7385", "28.2090", "28.2150"],
    },
    {"display_name": "Pretoria, City of Tshwane, Gauteng, South Africa", "lat": "-25.7459", "lon": "28.1879", "type": "city"},
]


class FakeClock:
    def __init__(self):
        self.t = 100.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def make(handler, clock=None):
    clock = clock or FakeClock()
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(wrapped))
    return Geocoder("https://nominatim.example/search", client, clock=clock, sleep=clock.sleep), calls, clock


def test_parses_results_and_sends_policy_headers():
    geo, calls, _ = make(lambda r: httpx.Response(200, json=SAMPLE))
    res = geo.search("union buildings")
    assert res[0]["name"] == "Union Buildings"
    assert res[0]["kind"] == "building"  # "yes" falls back to the category
    assert res[0]["detail"] == "Government Avenue, Arcadia, South Africa"  # postcode dropped
    assert res[0]["bbox"] == [28.209, -25.742, 28.215, -25.7385]
    assert res[1]["name"] == "Pretoria" and res[1]["bbox"] is None
    req = calls[0]
    assert req.headers["User-Agent"] == USER_AGENT
    assert "@" not in USER_AGENT  # no personal details
    assert req.url.params["format"] == "jsonv2"
    assert req.url.params["q"] == "union buildings"


def test_cache_avoids_repeat_requests():
    geo, calls, _ = make(lambda r: httpx.Response(200, json=SAMPLE))
    geo.search("Pretoria")
    geo.search("  pretoria ")
    assert len(calls) == 1


def test_rate_limited_to_one_request_per_second():
    geo, calls, clock = make(lambda r: httpx.Response(200, json=[]))
    geo.search("a")
    geo.search("b")
    assert len(calls) == 2
    assert clock.slept and clock.slept[-1] == pytest.approx(1.0)


def test_coordinates_answered_locally():
    geo, calls, _ = make(lambda r: httpx.Response(500))
    res = geo.search("-25.74, 28.21")
    assert calls == []
    assert res[0]["lat"] == -25.74 and res[0]["kind"] == "coordinates"


@pytest.mark.parametrize(("q", "expected"), [("-25.74, 28.21", (-25.74, 28.21)), ("10 20", (10, 20)), ("Paris", None)])
def test_parse_coords(q, expected):
    assert parse_coords(q) == expected


@pytest.mark.parametrize("q", ["95, 10", "28, 200", "151.2, -33.8"])
def test_impossible_coordinates_are_explained_and_not_sent(q):
    geo, calls, _ = make(lambda r: httpx.Response(200, json=[]))
    with pytest.raises(BadCoordinates, match="latitude first"):
        geo.search(q)
    assert calls == []


def test_errors_become_readable():
    geo, _, _ = make(lambda r: httpx.Response(503))
    with pytest.raises(GeocodeError, match="error"):
        geo.search("x")

    def boom(r):
        raise httpx.ConnectError("offline")

    geo, _, _ = make(boom)
    with pytest.raises(GeocodeError, match="not reachable"):
        geo.search("y")


def test_empty_query():
    geo, calls, _ = make(lambda r: httpx.Response(200, json=[]))
    assert geo.search("   ") == []
    assert calls == []


def test_names_come_in_the_language_asked_for():
    geo, calls, _ = make(lambda r: httpx.Response(200, json=SAMPLE))
    geo.search("prague")
    geo.search("prague", "cs")  # not the English answer from the cache
    geo.search("Prague", "cs")
    assert [c.headers["Accept-Language"] for c in calls] == ["en", "cs,en;q=0.5"]
