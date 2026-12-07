import json
from datetime import date
from pathlib import Path

import pytest

from treasurer.flights import research_flights
from treasurer.hotels import research_hotels

FX = Path(__file__).parent / "fixtures" / "rapidapi"


def load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


def hotel_fetch(details=None):
    """Saved responses. `details` overrides the details sample (e.g. to flip breakfast)."""
    def fetch(host, path, **params):
        if path.endswith("searchDestination"):
            return load("hotel_destination.json")
        if path.endswith("searchHotels"):
            return load("hotels_search.json")
        d = details or load("hotel_details.json")
        return {"data": {**d["data"], "hotel_name": f"Hotel {params['hotel_id']}"}}
    return fetch


def hotels(fetch, **kw):
    return research_hotels("Boulder, CO", date(2027, 3, 20), date(2027, 3, 22), 3, 10, fetch=fetch, **kw)


def test_hotels_have_required_fields_and_recommendation():
    r = hotels(hotel_fetch())
    assert 1 <= len(r["options"]) <= 3 and r["recommendation"] in r["options"] and r["why"]
    o = r["recommendation"]
    assert o["address"] and o["room_type"] and o["rate_per_night"] > 0 and o["nights"] == 2
    assert o["phone"] is None and "hotels.com" in r["verify_url"]


def test_hotel_rate_is_per_room_per_night():
    r = hotels(hotel_fetch())
    first = min(h["property"]["priceBreakdown"]["grossPrice"]["value"]
                for h in load("hotels_search.json")["data"]["hotels"])
    assert min(o["rate_per_night"] for o in r["options"]) == pytest.approx(first / 2 / 3, abs=0.01)


def test_breakfast_unknown_is_said_not_assumed():
    d = load("hotel_details.json")
    d["data"].pop("hotel_include_breakfast")
    r = hotels(hotel_fetch(d))
    assert all(o["breakfast_included"] is None for o in r["options"])


def test_breakfast_preferred_when_any_option_has_it():
    base = load("hotel_details.json")

    def fetch(host, path, **params):
        out = hotel_fetch(base)(host, path, **params)
        if path.endswith("getHotelDetails"):
            out["data"]["hotel_include_breakfast"] = 1 if params["hotel_id"] != min_id else 0
        return out
    cheapest = min(load("hotels_search.json")["data"]["hotels"],
                   key=lambda h: h["property"]["priceBreakdown"]["grossPrice"]["value"])
    min_id = cheapest["hotel_id"]  # the cheapest has no breakfast, the others do
    r = hotels(fetch)
    assert r["recommendation"]["breakfast_included"] is True
    assert r["recommendation"]["name"] != cheapest["property"]["name"]


def test_breakfast_not_required_when_flag_off():
    assert hotels(hotel_fetch(), prefer_breakfast=False)["recommendation"]["rate_per_night"] == \
        min(o["rate_per_night"] for o in hotels(hotel_fetch())["options"])


def test_unknown_city_raises():
    with pytest.raises(ValueError):
        hotels(lambda host, path, **p: {"data": []})


def flight_fetch(host, path, **params):
    return load("flights_outbound.json" if path.endswith("searchFlights") else "flights_return.json")


def test_flights_recommend_cheapest_with_return():
    r = research_flights("DEN", "PHX", date(2027, 3, 20), date(2027, 3, 22), 10, fetch=flight_fetch)
    best = r["recommendation"]
    assert best["rate_per_ticket"] == min(o["rate_per_ticket"] for o in r["options"])
    assert best["total"] == best["rate_per_ticket"] * 10
    assert best["flight_numbers"] and best["returning_flight"]["flight_numbers"]
    assert r["why"] and r["verify_url"].startswith("https://www.google.com/travel/flights")


def test_flights_none_found(monkeypatch):
    monkeypatch.setattr("treasurer.flights.RETRY_SECONDS", 0)
    r = research_flights("DEN", "PHX", date(2027, 3, 20), date(2027, 3, 22), 2,
                         fetch=lambda *a, **k: {"data": {"itineraries": {}}})
    assert r["recommendation"] is None and r["why"]


def test_flights_retry_after_empty_answer(monkeypatch):
    monkeypatch.setattr("treasurer.flights.RETRY_SECONDS", 0)
    calls = []

    def flaky(host, path, **params):
        if path.endswith("searchFlights"):
            calls.append(1)
            if len(calls) == 1:
                return {"data": {"itineraries": {"topFlights": [], "otherFlights": []}}}
        return flight_fetch(host, path, **params)
    r = research_flights("DEN", "PHX", date(2027, 3, 20), date(2027, 3, 22), 2, fetch=flaky)
    assert len(calls) == 2 and r["recommendation"] is not None


from treasurer.vehicles import TYPES, classify, research_vehicles


def car_fetch(host, path, **params):
    return load("car_destination.json" if path.endswith("searchDestination") else "cars_search.json")


def vehicles(travelers=10, fetch=car_fetch):
    return research_vehicles("Phoenix Sky Harbor Airport", date(2027, 3, 20), date(2027, 3, 22),
                             travelers, fetch=fetch)


def test_vehicle_types_match_the_form():
    r = vehicles()
    assert r["options"] and all(o["vehicle_type"] in TYPES for o in r["options"])
    assert len({o["vehicle_type"] for o in r["options"]}) == len(r["options"])  # one per type


def test_vehicle_count_covers_headcount_and_total_adds_up():
    for o in vehicles(10)["options"]:
        assert o["vehicles_needed"] * o["seats"] >= 10
        assert o["total"] == pytest.approx(o["vehicles_needed"] * o["price_per_vehicle"])


def test_vehicle_recommendation_prefers_fewer_vehicles_with_why_and_verify():
    r = vehicles()
    best = r["recommendation"]
    score = lambda o: o["total"] + 50 * o["vehicles_needed"]
    assert score(best) == min(score(o) for o in r["options"])
    assert r["why"] and "enterprise.com" in r["verify_url"]


def test_penalty_makes_one_van_beat_slightly_cheaper_cars():
    # Live-like numbers: 2 cars $208 vs one 12-passenger van $220. Fewer vehicles wins.
    assert vehicles(10)["recommendation"]["vehicle_type"] == "12-Passenger Van"
    assert research_vehicles("x", date(2027, 3, 20), date(2027, 3, 22), 10, vehicle_penalty=0,
                             fetch=car_fetch)["recommendation"]["total"] ==         min(o["total"] for o in vehicles(10)["options"])


def test_not_enough_drivers_rules_out_options():
    r = research_vehicles("x", date(2027, 3, 20), date(2027, 3, 22), 10, drivers=["Ann Archer"], fetch=car_fetch)
    ok = [o for o in r["options"] if o["enough_drivers"]]
    assert ok and all(o["vehicles_needed"] == 1 for o in ok)
    assert r["recommendation"]["vehicles_needed"] == 1 and r["recommendation"]["enough_drivers"]


def test_no_option_has_enough_drivers_is_flagged():
    r = research_vehicles("x", date(2027, 3, 20), date(2027, 3, 22), 30, drivers=["Ann Archer"], fetch=car_fetch)
    assert r["recommendation"]["enough_drivers"] is False
    assert r["why"].startswith("NOT ENOUGH DRIVERS")
    assert r["recommendation"]["vehicles_needed"] == min(o["vehicles_needed"] for o in r["options"])


def test_driver_check_skipped_when_not_given():
    assert all(o["enough_drivers"] is None for o in vehicles()["options"])


def test_bigger_group_needs_more_vehicles():
    small = {o["vehicle_type"]: o["vehicles_needed"] for o in vehicles(4)["options"]}
    big = {o["vehicle_type"]: o["vehicles_needed"] for o in vehicles(14)["options"]}
    assert all(big[t] >= small[t] for t in small)


@pytest.mark.parametrize("subtitle,seats,expected", [
    ("or similar small car", 4, "Compact"), ("or similar medium car", 5, "Full Size"),
    ("or similar large car", 5, "Full Size"), ("or similar minivan", 7, "Minivan"),
    ("or similar minivan", 12, "12-Passenger Van"), ("or similar SUV", 7, "Large SUV"),
    ("or similar SUV", 5, None), ("or similar premium car", 5, None)])
def test_classify(subtitle, seats, expected):
    assert classify(subtitle, seats) == expected


def test_no_cars_or_unknown_place():
    empty = lambda host, path, **p: {"data": {"content": {"items": []}}} if "Rentals" in path else car_fetch(host, path, **p)
    assert vehicles(fetch=empty)["recommendation"] is None
    with pytest.raises(ValueError):
        vehicles(fetch=lambda *a, **k: {"data": []})
