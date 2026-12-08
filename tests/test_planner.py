"""Planner logic with sample travel data and a fake map service (no network)."""
import json
from datetime import date
from pathlib import Path
from urllib.parse import unquote_plus

import pytest

from treasurer import flights, geo, planner
from treasurer.hotels import find_hotels_near
from treasurer.planner import Plan, clean_patch, rank
from treasurer.roster import list_people
from treasurer.sources import SampleData, cached
from treasurer.vehicles import search_listings

REAL = str(Path(__file__).resolve().parent / "fixtures" / "budget_v2_snapshot.xlsx")
TODAY = date(2026, 12, 7)
PHOENIX, GOLDEN = (33.4484, -112.0740), (39.7555, -105.2211)


def fake_map(url):
    """Stands in for Nominatim and OSRM: straight-line driving at 40 mph."""
    if "nominatim" in url:
        q = unquote_plus(url.split("&q=")[1])
        lat, lon = GOLDEN if "Golden, CO" in q else PHOENIX
        return [{"lat": str(lat), "lon": str(lon)}]
    pairs = url.split("/driving/")[1].split("?")[0].split(";")
    points = [tuple(reversed([float(x) for x in p.split(",")])) for p in pairs]
    meters = [geo.straight_miles(points[0], p) * 1609.344 for p in points]
    return {"distances": [meters], "durations": [[m / 1609.344 / 40 * 3600 for m in meters]]}


@pytest.fixture
def people():
    return list_people(REAL)


@pytest.fixture
def form(people):
    return {"tournament_name": "New Years Fest", "competition_type": "Club",
            "facility": "Sample Fields", "street": "100 Sample Way",
            "city_state": "Phoenix, AZ", "zip": "85004",
            "start_date": "2027-01-09", "start_time": "09:00", "end_date": "2027-01-10",
            "end_time": "15:00", "days_before": 1, "days_after": 0,
            "going": [p["name"] for p in people], "travel_mode": "fly", "lodging": "hotel",
            "rooms": 2, "breakfast": True}


def make(form, tmp_path, **kw):
    """Plans get their own copy of the workbook, since approving writes to it."""
    book = tmp_path / "budget.xlsx"
    book.write_bytes(Path(REAL).read_bytes())
    plan = Plan(form, str(book), fetch=SampleData(), geo_fetch=fake_map, today=TODAY,
                out_root=str(tmp_path), **kw)
    plan.search()
    return plan


def test_airport_cars_are_searched_at_the_airport(form, tmp_path):
    airport = (44.88, -93.22)
    for found, expected in [
        ([(2.88, 101.50), (44.883, -93.211)], (44.883, -93.211)),  # skips a far-off namesake
        ([], airport),                                             # name not known at all
    ]:
        searched = []

        def fetch(host, path, **p):
            if path.endswith("searchDestination"):
                return {"data": [{"coordinates": {"latitude": a, "longitude": b}} for a, b in found]}
            searched.append((p["pick_up_latitude"], p["pick_up_longitude"]))
            return SampleData()(host, path, **p)

        search_listings("MSP", date(2027, 1, 8), date(2027, 1, 10), 6, fetch=fetch, near=airport)
        assert searched == [expected]


def test_a_failed_car_search_is_tried_again(form, tmp_path):
    plan = make(form, tmp_path)
    sample, broken = plan.fetch, [True]

    def fetch(host, path, **p):
        if broken[0] and "/cars/" in path:
            raise RuntimeError("busy")
        return sample(host, path, **p)

    plan.fetch = fetch
    flight = plan.view()["suggested"]["flight"]
    plan.pick("flight", flight)
    assert not plan.cars and "busy" in plan.view()["messages"]["cars"]
    broken[0] = False
    plan.pick("flight", flight)  # clicking the same flight again
    assert plan.cars and "cars" not in plan.view()["messages"]


def test_score_makes_a_close_hotel_beat_a_slightly_cheaper_far_one():
    far = {"id": "far", "price": 600, "miles": 14, "trips": 12}
    near = {"id": "near", "price": 690, "miles": 2, "trips": 12}
    ranked = rank([far, near], 1.0)
    assert [o["id"] for o in ranked] == ["near", "far"]
    assert [o["score"] for o in ranked] == [714, 768]
    assert rank([far, near], 0)[0]["id"] == "far"  # $0 a mile is price only


def test_unknown_distance_ranks_last():
    unknown = {"id": "u", "price": 1, "miles": None, "trips": 2}
    known = {"id": "k", "price": 500, "miles": 3, "trips": 2}
    assert rank([unknown, known], 1)[0]["id"] == "k"


def test_two_airports_closest_and_closest_major():
    codes = [a["iata"] for a in geo.nearby_airports(PHOENIX)]
    assert codes[0] == "PHX" and len(codes) == 2


def test_clean_patch_checks_values(people):
    first = people[0]["name"].split()[0]
    clean, problems = clean_patch({"start_date": "2027-01-09", "start_time": "9:00 PM",
                                   "end_date": "soon", "going": [first, "Nobody Here"],
                                   "travel_mode": "teleport", "days_before": 99, "zip": "85004"}, people)
    assert clean == {"start_date": "2027-01-09", "start_time": "21:00",
                     "going": [people[0]["name"]], "zip": "85004"}
    assert len(problems) == 4


def test_people_list_has_no_cwids(people):
    assert people and all(set(p) == {"name", "role", "driver"} for p in people)


def test_blank_form_is_refused(form, tmp_path):
    del form["end_date"]
    with pytest.raises(ValueError, match="end date"):
        make(form, tmp_path)


def test_search_gives_ranked_options_with_price_and_miles(form, tmp_path):
    view = make(form, tmp_path).view()
    assert view["dates"] == {"depart": "2027-01-08", "back": "2027-01-10", "nights": 2}
    assert 0 < len(view["flights"]) <= 5 and len(view["hotels"]) == 5
    for section in ("flights", "hotels"):
        scores = [o["score"] for o in view[section]]
        assert scores == sorted(scores)
        assert all(o["price"] > 0 and o["miles"] is not None for o in view[section])


def test_distance_is_applied_before_cutting_to_five(form, tmp_path):
    plan = make(form, tmp_path)
    by_price = [h["name"] for h in plan.view(0)["hotels"]]
    by_distance = [h["name"] for h in plan.view(10)["hotels"]]
    assert "Sample Inn G" not in by_price      # the priciest of eight...
    assert "Sample Inn G" in by_distance       # ...but next door to the venue


def test_same_day_arrival_drops_late_flights(form, tmp_path):
    form.update(days_before=0, start_time="14:00")
    plan = make(form, tmp_path)
    assert plan.flights
    for f in plan.flights:
        assert planner.when(f["arrives"]) < plan._moment("start")


def test_no_flight_in_time_says_so(form, tmp_path):
    form.update(days_before=0, start_time="07:00")
    plan = make(form, tmp_path)
    assert not plan.flights and "day earlier" in plan.view()["messages"]["flights"]


def test_same_day_return_allows_time_to_reach_the_airport(form, tmp_path):
    plan = make(form, tmp_path)
    plan.pick("flight", plan.view()["suggested"]["flight"])
    assert plan.returns
    assert all(planner.when(r["departs"]).hour >= 17 for r in plan.returns)  # ends 15:00


def test_picking_a_flight_searches_cars_at_that_airport(form, tmp_path):
    plan = make(form, tmp_path)
    assert plan.view()["cars"] == []
    plan.pick("flight", plan.view()["suggested"]["flight"])
    cars = plan.view()["cars"]
    assert cars and len({c["vehicle_type"] for c in cars}) == len(cars)
    assert all(c["miles"] == 0 for c in cars if c["at_airport"])


def test_distance_makes_the_airport_counter_beat_a_cheaper_one_in_town(form, tmp_path):
    plan = make(form, tmp_path)
    plan.pick("flight", plan.view()["suggested"]["flight"])

    def minivan(rate):
        return next(c for c in plan.view(rate)["cars"] if c["vehicle_type"] == "Minivan")
    assert not minivan(0)["at_airport"]   # price only: the downtown counter is cheaper
    assert minivan(10)["at_airport"]      # miles matter: the one in the terminal wins


def full_pick(plan):
    plan.pick("flight", plan.view()["suggested"]["flight"])
    plan.pick("return", "0")
    view = plan.view()
    plan.pick("car", view["suggested"]["car"])
    plan.pick("hotel", view["suggested"]["hotel"])


def test_quote_adds_up_and_uses_confirmed_prices(form, tmp_path):
    plan = make(form, tmp_path)
    full_pick(plan)
    paperwork = {"registration_fee_type": "online", "registration_fee_amount": 300}
    q = plan.quote(paperwork)
    assert q["total"] == pytest.approx(sum(q[k] for k in ("registration", "lodging", "transport",
                                                          "flights", "bags")))
    assert q["affordable"] is True and q["cash_on_hand"] == 13927.3
    assert plan.quote(paperwork, {"hotel_rate": 500})["lodging"] == 500 * 2 * 2


def test_itinerary_marks_unconfirmed_and_needs_approval(form, tmp_path):
    plan = make(form, tmp_path)
    full_pick(plan)
    out = plan.itinerary({"excused_absences": "Yes"}, {})
    assert "Rate Per Night:** $" in out["text"] and "(TODO: verify)" in out["text"]
    assert any("Hotels.com Link" in t for t in out["todos"])
    state = json.loads((plan.folder / "review.json").read_text())
    assert state["status"] == "pending_review"
    assert plan.approve()["final"] is True
    assert (plan.folder / "travel_roster.txt").exists()
    assert [s["title"].split()[0] for s in out["booking"]] == ["Flights", "Hotel:", "Rental"]
    assert "Fri Jan 8, " in out["booking"][0]["steps"][0]  # never the day-first API format


def test_approval_waits_until_everything_is_picked(form, tmp_path):
    plan = make(form, tmp_path)
    assert plan.approve()["final"] is False  # nothing to approve yet
    out = plan.itinerary({}, {})
    assert out["unpicked"] == ["flight", "return flight", "car", "hotel"]
    assert plan.approve()["final"] is False
    full_pick(plan)
    assert plan.approve()["final"] is False  # that draft was built without the picks
    plan.itinerary({}, {})
    assert plan.approve()["final"] is True


def test_a_hotel_still_has_a_price_when_its_details_cannot_be_read(form, tmp_path):
    plan = make(form, tmp_path)
    sample = plan.fetch

    def fetch(host, path, **p):
        if path.endswith("getHotelDetails"):
            raise RuntimeError("quota used up")
        return sample(host, path, **p)

    plan.fetch = fetch
    full_pick(plan)
    hotel = plan._chosen("hotel")
    assert plan.quote()["lodging"] == pytest.approx(hotel["price"], abs=0.05)
    assert plan.view()["hotels"][0]["rate_per_night"] > 0
    assert "Rate Per Night:** $" in plan.itinerary({}, {})["text"]


def test_clicking_the_picked_flight_again_keeps_the_return(form, tmp_path):
    plan = make(form, tmp_path)
    full_pick(plan)
    picks = dict(plan.picks)
    plan.pick("flight", picks["flight"])
    assert plan.picks == picks


def test_cars_are_searched_again_for_a_new_arrival_time(form, tmp_path):
    plan = make(form, tmp_path)
    sample, times = plan.fetch, []

    def fetch(host, path, **p):
        if path.endswith("searchCarRentals"):
            times.append(p["pick_up_time"])
        return sample(host, path, **p)

    plan.fetch = fetch
    first = plan.flights[0]
    later = next(f for f in plan.flights
                 if f["airport"] == first["airport"] and f["arrives"] != first["arrives"])
    plan.pick("flight", first["id"])
    plan.pick("car", plan.view()["suggested"]["car"])
    car = plan._chosen("car")
    plan.pick("flight", later["id"])
    assert times == [planner.when(f["arrives"]).strftime("%H:%M") for f in (first, later)]
    assert plan._chosen("car")["vehicle_type"] == car["vehicle_type"]  # same offer stays picked
    assert plan._chosen("car")["supplier"] == car["supplier"]


def test_chat_summary_follows_the_slider_and_names_the_picks(form, tmp_path):
    plan = make(form, tmp_path)
    assert plan.summary_for_chat()["picked"]["flight"] is None
    full_pick(plan)
    for rate in (0, 10):
        summary, view = plan.summary_for_chat(rate), plan.view(rate)
        assert [line.split(",")[0] for line in summary["hotels"]] == [h["name"] for h in view["hotels"]]
    for key in ("flight", "return", "hotel", "car"):
        assert summary["picked"][key] in summary[key + "s"]


def test_changing_the_itinerary_drops_approval(form, tmp_path):
    plan = make(form, tmp_path)
    full_pick(plan)
    plan.itinerary({}, {})
    plan.approve()
    (plan.folder / "itinerary.md").write_text("edited", encoding="utf-8")
    assert plan.approve()["final"] is False


def test_drive_trip_has_no_flights_and_rents_near_campus(form, tmp_path):
    form.update(travel_mode="drive_rental")
    view = make(form, tmp_path).view()
    assert view["flights"] == [] and view["cars"]
    assert not any(c["at_airport"] for c in view["cars"])
    assert view["sections"] == {"flights": False, "cars": True, "hotels": True}


def test_cache_reuses_answers_but_not_empty_flight_results(tmp_path):
    calls = []

    def fetch(host, path, **p):
        calls.append(path)
        return {"data": {"itineraries": {}}} if path == "/f" else {"data": [1]}
    get = cached(fetch, str(tmp_path))
    get("h", "/x", a=1), get("h", "/x", a=1), get("h", "/f"), get("h", "/f")
    assert calls == ["/x", "/f", "/f"]


def test_a_connection_is_never_called_nonstop():
    leg = flights._leg({"departure_time": "a", "arrival_time": "b", "duration": {"text": "9 hr"},
                        "stops": 0, "layovers": [{"airport_code": "SAN", "duration_label": "6 hr"}],
                        "flights": [{"airline": "X", "flight_number": "X 1"},
                                    {"airline": "X", "flight_number": "X 2"}]})
    assert leg["stops"] == 1 and leg["layovers"] == ["SAN 6 hr"]


def test_hotels_are_searched_around_the_venue_and_widened_if_too_few():
    radii = []

    def fetch(host, path, **p):
        radii.append(p["radius"])
        count = 1 if p["radius"] == 10 else 6
        return {"data": {"result": [{
            "hotel_id": i, "hotel_name": f"H{i}", "latitude": p["latitude"], "longitude": p["longitude"],
            "review_score": 8, "composite_price_breakdown": {"gross_amount": {"value": 500 - i}},
        } for i in range(count)]}}
    found = find_hotels_near(PHOENIX, date(2027, 1, 8), date(2027, 1, 10), 2, 6, fetch)
    assert radii == [10, 40] and len(found) == 6
    assert found[0]["property"]["name"] == "H5"  # cheapest first


def test_enterprise_listing_is_preferred_for_its_vehicle_type(form, tmp_path):
    plan = make(form, tmp_path)
    plan.pick("flight", plan.view()["suggested"]["flight"])
    pricey = next(c for c in plan.cars if c["vehicle_type"] == "Minivan" and c["at_airport"])
    pricey.update(supplier="Enterprise", price=900.0)
    view = plan.view()
    assert next(c for c in view["cars"] if c["vehicle_type"] == "Minivan")["supplier"] == "Enterprise"
    assert view["suggested"]["car"] == pricey["id"]


def test_api_error_messages_are_shown_not_swallowed(tmp_path):
    get = cached(lambda *a, **k: {"message": "You are not subscribed to this API."}, str(tmp_path))
    with pytest.raises(RuntimeError, match="not subscribed"):
        get("h", "/x")


def test_hotels_com_link_names_the_property_and_splits_people_into_rooms():
    url = planner.hotels_com_url("Sleep Inn", "16630 North Scottsdale Road, Scottsdale, AZ 85339",
                                 "Phoenix, AZ", date(2027, 1, 8), date(2027, 1, 10), 2, 7)
    assert "destination=Scottsdale%2C+AZ" in url and "hotelName=Sleep+Inn" in url
    assert "adults=4%2C3&rooms=2" in url


def test_bag_fees_can_make_a_dearer_fare_rank_first(form, tmp_path):
    plan = make(form, tmp_path)                       # everyone brings a carry-on
    best = plan.view()["flights"][0]
    assert best["bags"]["carry_on"] == 1 and best["bag_cost"] == 0
    plan.set_fees({"carry_on": 0})                    # free bags: back to the cheapest fare
    assert plan.view()["flights"][0]["price"] < best["price"]


def test_a_backpack_costs_nothing_and_extra_bags_cost_each_way(form, tmp_path):
    leg = {"bags": {"carry_on": 0, "checked": 0}}
    n = len(form["going"])
    assert make({**form, "bags": "backpack"}, tmp_path).bag_cost(leg) == 0
    assert make({**form, "bags": "carry_on_checked"}, tmp_path).bag_cost(leg) == (60 + 45) * n


def test_bag_fees_are_in_the_total_the_budget_check_and_the_paperwork(form, tmp_path):
    plan = make({**form, "bags": "checked"}, tmp_path)
    full_pick(plan)
    q, n = plan.quote(), len(form["going"])
    assert q["bags"] == 2 * 45 * n
    plan.set_fees({"checked": 0})
    assert plan.quote()["remaining_after"] == pytest.approx(q["remaining_after"] + q["bags"])
    plan.set_fees({"checked": 45})
    out = plan.itinerary({}, {})
    assert "Estimated airline bag fees: $" in out["text"]
    assert any("Add bags" in line for line in out["booking"][0]["steps"])


def test_silly_bag_fee_is_refused(form, tmp_path):
    with pytest.raises(ValueError, match="between"):
        make(form, tmp_path).set_fees({"checked": -1})


class ThreeAirlines(SampleData):
    """Cheap lists $100 but its evening flight home makes it $400. Fair is $200 either way.
    Pricey lists $900. Early only ever flies home in the morning."""
    FARES = {"Cheap": (100, 400), "Fair": (200, 200), "Pricey": (900, 900), "Early": (50, None)}

    def __init__(self, airlines=("Cheap", "Fair", "Pricey")):
        self.airlines, self.asked = airlines, []

    def _searchFlights(self, p):
        day = date.fromisoformat(p["outbound_date"])
        found = []
        for name in self.airlines:
            for hour in (6, 9, 12):
                f = self._flight(day, hour, 0, f"{name[0]} {hour}", self.FARES[name][0], 1, "DEN", "PHX")
                f["flights"][0]["airline"] = name
                f["next_token"] = f"{name}|{p['return_date']}"
                found.append(f)
        return {"data": {"itineraries": {"topFlights": found, "otherFlights": []}}}

    def _getNextFlights(self, p):
        name, back = p["next_token"].split("|")
        self.asked.append(name)
        day, (listed, evening) = date.fromisoformat(back), self.FARES[name]
        legs = [self._flight(day, 7, 0, "H 1", listed, 1, "PHX", "DEN")]
        if evening:
            legs.append(self._flight(day, 20, 0, "H 2", evening, 1, "PHX", "DEN"))
        for leg in legs:
            leg["flights"][0]["airline"] = name
        return {"data": {"itineraries": {"topFlights": legs, "otherFlights": []}}}


def planned(form, tmp_path, fetch):
    plan = Plan(form, REAL, fetch=fetch, geo_fetch=fake_map, today=TODAY, out_root=str(tmp_path))
    plan.search()
    return plan


def test_same_day_trips_rank_by_the_real_round_trip_fare(form, tmp_path):
    fetch = ThreeAirlines()
    view = planned(form, tmp_path, fetch).view()
    assert view["flights"][0]["airline"] == "Fair"                 # not the $100 listing
    cheap = [f for f in view["flights"] if f["airline"] == "Cheap"]
    assert all(f["rate_per_ticket"] == 400 and f["from_rate"] == 100 for f in cheap)
    assert {f["basis"] for f in view["flights"]} == {"checked", "estimated"}
    assert "Pricey" not in fetch.asked                             # never near the top: no request
    assert len(fetch.asked) == 4                                   # two airlines at two airports


def test_staying_longer_needs_no_extra_requests(form, tmp_path):
    fetch = ThreeAirlines()
    view = planned({**form, "days_after": 1}, tmp_path, fetch).view()
    assert fetch.asked == [] and view["flights"][0]["airline"] == "Cheap"
    assert "flights" not in view["messages"]


def test_airline_with_no_late_flight_home_ranks_last(form, tmp_path):
    view = planned(form, tmp_path, ThreeAirlines(("Early", "Fair"))).view()
    assert view["flights"][0]["airline"] == "Fair"
    assert view["flights"][0]["basis"] != "no_return"
    assert all(f["basis"] == "no_return" for f in view["flights"] if f["airline"] == "Early")


def test_picking_a_flight_keeps_the_total_equal_to_its_card(form, tmp_path):
    plan = planned(form, tmp_path, ThreeAirlines())
    cheap = next(f for f in plan.view()["flights"] if f["airline"] == "Fair")
    plan.pick("flight", cheap["id"])
    assert plan.quote()["flights"] == cheap["price"]


def test_an_unanswered_lookup_keeps_the_starting_fare(form, tmp_path, monkeypatch):
    class Silent(ThreeAirlines):
        def _getNextFlights(self, p):
            return {"data": {"itineraries": {}}}
    monkeypatch.setattr(flights, "RETRY_SECONDS", 0)
    view = planned(form, tmp_path, Silent()).view()
    assert {f["basis"] for f in view["flights"]} == {"from"}
    assert "could not be checked" in view["messages"]["flights"]


def test_approving_adds_a_proposed_trip_to_the_budget(form, tmp_path):
    from treasurer import budget
    plan = make(form, tmp_path)
    full_pick(plan)
    quote = plan.itinerary({}, {}) and plan.draft_quote
    out = plan.approve()
    assert out["final"] is True and out["budget_row"]["total"] == quote["total"]
    trips = [t for t in budget.load(plan.budget_path)["trips"] if t["tournament"] == "New Years Fest"]
    assert [t["type"] for t in trips] == ["Proposed"]
