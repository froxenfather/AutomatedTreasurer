import pytest

from treasurer.mileage import METERS_PER_MILE, research_mileage

# Saved sample responses (shape of the real Nominatim / OSRM replies), so no live calls.
GEO = {"golden": [{"lon": "-105.2211", "lat": "39.7555"}],
       "boulder": [{"lon": "-105.2705", "lat": "40.0150"}]}
ROUTE = {"code": "Ok", "routes": [
    {"distance": 40000, "duration": 2900.0},
    {"distance": 33247.7, "duration": 2183.9},
]}


def fake_fetch(url):
    if "nominatim" in url:
        return GEO["golden" if "Golden" in url else "boulder"] if "nowhere" not in url else []
    return ROUTE


def test_shortest_route_is_recommended():
    r = research_mileage("Golden, CO", "Boulder, CO", fake_fetch)
    assert r["category"] == "mileage"
    assert [o["one_way_miles"] for o in r["options"]] == sorted(o["one_way_miles"] for o in r["options"])
    assert r["recommendation"] == r["options"][0]
    assert r["recommendation"]["one_way_miles"] == pytest.approx(33247.7 / METERS_PER_MILE, abs=0.1)
    assert r["recommendation"]["round_trip_miles"] == pytest.approx(2 * 33247.7 / METERS_PER_MILE, abs=0.1)


def test_always_has_recommendation_why_and_verify_link():
    r = research_mileage("Golden, CO", "Boulder, CO", fake_fetch)
    assert r["why"] and r["verify_url"].startswith("https://www.google.com/maps/dir/")


def test_unknown_place_raises():
    with pytest.raises(ValueError, match="Could not find"):
        research_mileage("Golden, CO", "nowhere", fake_fetch)


def test_no_route_raises():
    def no_route(url):
        return fake_fetch(url) if "nominatim" in url else {"code": "NoRoute", "routes": []}
    with pytest.raises(ValueError, match="No driving route"):
        research_mileage("Golden, CO", "Boulder, CO", no_route)
