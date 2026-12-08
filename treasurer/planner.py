"""Tournament planner behind the web page. No AI here, just code.

Trip form -> searches -> options ranked by price plus miles -> picks -> itinerary and
booking steps. Every option carries `price` (whole group), `miles` (one way) and `trips`
(how many one-way drives of that length the group would make), and flights also `bag_cost`
(estimated fees for bags the fare does not include, whole group, round trip), so

    score = price + bag_cost + dollars_per_mile * miles * trips
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

from . import budget, geo, review
from .club import load_club_config
from .cost import trip_cost
from .deadline import check_deadline
from .flights import research_flights, return_flights
from .hotels import find_hotels_near, hotel_option
from .itinerary import build_itinerary
from .money import money
from .roster import build_roster, drivers_on_trip, pick_drivers, write_roster
from .vehicles import TYPES, search_listings

TOP = 5
MAX_RETURN_CHECKS = 8  # most extra "flight home" requests per search
DEFAULT_RATE = 1.0     # dollars a mile of driving is "worth" when ranking
SEATS_GUESS = 5        # to guess the number of vehicles before one is picked
YOUNGEST_DRIVER = 21   # priced at this age so under-25 fees are not hidden
# Estimates per bag, each way, for a bag the fare doesn't include (looked up December 2026:
# most big airlines charge about $45 for a first checked bag; Frontier's carry-on runs
# roughly $39-99). The treasurer can change them on the page.
BAG_FEES = {"carry_on": 60.0, "checked": 45.0}
BAG_NEEDS = {"backpack": (0, 0), "carry_on": (1, 0), "checked": (0, 1), "carry_on_checked": (1, 1)}
AIRPORT_PICKUPS = ("in terminal", "shuttle bus", "free shuttle", "meet and greet")

# ------------------------------------------------------------------------------- the form
FIELDS = {  # form field -> kind (a tuple lists the allowed choices)
    "tournament_name": "text", "competition_type": "text", "facility": "text", "street": "text",
    "city_state": "text", "zip": "text", "start_date": "date", "start_time": "time",
    "end_date": "date", "end_time": "time", "days_before": "int", "days_after": "int",
    "going": "names", "travel_mode": ("fly", "drive_rental", "drive_own"),
    "lodging": ("hotel", "free_stay", "day_trip"), "rooms": "int", "breakfast": "bool",
    "bags": tuple(BAG_NEEDS),
}
REQUIRED = ("tournament_name", "competition_type", "facility", "street", "city_state", "zip",
            "start_date", "start_time", "end_date", "end_time", "going", "travel_mode", "lodging")
LIMITS = {"days_before": (0, 14), "days_after": (0, 14), "rooms": (1, 30)}

GAS = {"personal": "Yes, we are taking personal vehicle(s) and want reimbursement and will save all gas receipts.",
       "rental": "Yes, we are taking rental vehicle(s) and want reimbursement and will save all gas receipts.",
       "none": "No, I don't want reimbursement."}
TRANSPORT = {"fly": ["Airfare", "Rental Vehicles"], "drive_rental": ["Rental Vehicles"],
             "drive_own": ["Personal Vehicles"]}


def _time(value) -> str:
    """'9:00 AM' or '09:00' -> '09:00'."""
    text = str(value).strip().upper().replace(".", "")
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M")
        except ValueError:
            pass
    raise ValueError(f"{value!r} is not a time")


def _clock(hhmm: str) -> str:
    return datetime.strptime(hhmm, "%H:%M").strftime("%I:%M %p").lstrip("0")


def clean_patch(patch: dict, people: list[dict]) -> tuple[dict, list[str]]:
    """Check values for form blanks. Returns what is usable and a note per rejected value."""
    names = {p["name"].lower(): p["name"] for p in people}
    firsts: dict[str, list[str]] = {}
    for p in people:
        firsts.setdefault(p["name"].split()[0].lower(), []).append(p["name"])
    clean, problems = {}, []
    for key, value in patch.items():
        kind = FIELDS.get(key)
        if kind is None:
            problems.append(f"{key}: not a form field")
            continue
        if value is None or value == "":
            continue
        try:
            if isinstance(kind, tuple):
                if value not in kind:
                    raise ValueError(f"must be one of {', '.join(kind)}")
                clean[key] = value
            elif kind == "text":
                clean[key] = " ".join(str(value).split())[:200]
            elif kind == "date":
                clean[key] = date.fromisoformat(str(value)).isoformat()
            elif kind == "time":
                clean[key] = _time(value)
            elif kind == "int":
                low, high = LIMITS[key]
                if not low <= int(value) <= high:
                    raise ValueError(f"must be between {low} and {high}")
                clean[key] = int(value)
            elif kind == "bool":
                clean[key] = value if isinstance(value, bool) else str(value).lower() in ("yes", "true")
            else:
                found = []
                for raw in value if isinstance(value, list) else [value]:
                    n = " ".join(str(raw).split()).lower()
                    match = names.get(n) or (firsts[n][0] if len(firsts.get(n, [])) == 1 else None)
                    if match is None:
                        problems.append(f"going: {raw!r} is not one person in the workbook")
                    elif match not in found:
                        found.append(match)
                if found:
                    clean[key] = found
        except (ValueError, TypeError) as e:
            problems.append(f"{key}: {e}")
    return clean, problems


def blanks(form: dict) -> list[str]:
    return [k for k in REQUIRED if not form.get(k)]


def trip_dates(form: dict) -> tuple[date, date]:
    start, end = date.fromisoformat(form["start_date"]), date.fromisoformat(form["end_date"])
    if end < start:
        raise ValueError("The tournament ends before it starts.")
    return (start - timedelta(days=form.get("days_before") or 0),
            end + timedelta(days=form.get("days_after") or 0))


# ------------------------------------------------------------------------------- ranking
def score(option: dict, rate: float) -> float:
    return round(option["price"] + option.get("bag_cost", 0)
                 + rate * (option["miles"] or 0) * option["trips"], 2)


def rank(options: list[dict], rate: float) -> list[dict]:
    """Best score first. Unknown distance goes after the others, and a flight with no way
    home goes last."""
    return sorted(({**o, "score": score(o, rate)} for o in options),
                  key=lambda o: (o.get("basis") == "no_return", o["miles"] is None,
                                 o["score"], o["price"]))


def when(text: str) -> datetime:
    """Flight times look like '20-03-2027 02:11 PM'."""
    return datetime.strptime(text, "%d-%m-%Y %I:%M %p")


def _plain(text: str) -> str:
    """'08-01-2027 07:30 PM' (day first) -> 'Fri Jan 8, 7:30 PM', so it can't be misread."""
    t = when(text)
    return f"{t:%a %b} {t.day}, {t.hour % 12 or 12}:{t:%M %p}"


def _counter_queries(name: str, state: str) -> list[str]:
    """Rental counters are named like 'Tempe - Priest Drive'."""
    if " - " in name:
        city, street = name.split(" - ", 1)
        return [f"{street}, {city}, {state}", f"{city}, {state}"]
    return [f"{name}, {state}"]


def _enterprise(car: dict) -> bool:
    """Rentals have to be booked on enterprise.com, so Enterprise's own listing comes first."""
    return (car.get("supplier") or "").lower().startswith("enterprise")


def hotels_com_url(name: str, address: str | None, city_state: str, check_in: date,
                   check_out: date, rooms: int, people: int) -> str:
    """A hotels.com search narrowed to one property. A hotel name given as the destination is
    dropped by hotels.com, and `rooms` alone is ignored: it wants adults per room ("3,3")."""
    parts = [x.strip() for x in (address or "").split(",")]
    state = city_state.split(",")[-1].strip()
    city = f"{parts[-2]}, {state}" if len(parts) >= 3 else city_state
    rooms = max(1, min(rooms, people))
    adults = ",".join(str(people // rooms + (i < people % rooms)) for i in range(rooms))
    return ("https://www.hotels.com/Hotel-Search?destination=" + quote_plus(city)
            + "&hotelName=" + quote_plus(name) + f"&startDate={check_in}&endDate={check_out}"
            + f"&adults={quote_plus(adults)}&rooms={rooms}")


def _listing(car: dict) -> tuple:
    """What makes a rental the same offer from one search to the next (ids are positions)."""
    return car["supplier"], car["vehicle_type"], car["pickup_location"], car["example"]


def _public(o: dict) -> dict:
    return {k: v for k, v in o.items() if k not in ("raw", "next_token", "likely_back")}


# ---------------------------------------------------------------------------------- plan
class Plan:
    """One trip being planned: its searches, the treasurer's picks, and the paperwork."""

    def __init__(self, form: dict, budget_path: str, *, fetch=None, geo_fetch=None,
                 reserve: float = 0.0, today: date | None = None, out_root: str = "output"):
        missing = blanks(form)
        if missing:
            raise ValueError("Still blank: " + ", ".join(m.replace("_", " ") for m in missing))
        self.form, self.budget_path, self.reserve = dict(form), budget_path, reserve
        self.fetch, self.geo_fetch = fetch, geo_fetch
        self.today = today or date.today()
        self.depart, self.back = trip_dates(form)
        if self.depart < self.today:
            raise ValueError(f"The trip would leave on {self.depart}, which has passed.")
        self.nights = (self.back - self.depart).days
        self.people = len(form["going"])
        self.rooms = form.get("rooms") or math.ceil(self.people / 4)
        self.guess_vehicles = math.ceil(self.people / SEATS_GUESS)
        self.drivers = drivers_on_trip(budget_path, form["going"])
        self.club = load_club_config()
        self.fees = dict(BAG_FEES)
        self.out_root = out_root
        slug = re.sub(r"[^a-z0-9]+", "-", form["tournament_name"].lower()).strip("-")[:40]
        self.folder = Path(out_root) / f"{self.depart}-{slug or 'trip'}"
        self.flights: list[dict] = []
        self.hotels: list[dict] = []
        self.cars: list[dict] = []
        self.returns: list[dict] = []
        self.airline_home: dict[tuple, dict] = {}  # (airport, airline) -> what its way home adds
        self.exact_home: dict[str, dict] = {}      # flight id -> its real cheapest way home
        self.return_checks = 0
        self.picks = {"flight": None, "return": None, "hotel": None, "car": None}
        self.messages: dict[str, str] = {}
        self._cars_for: tuple[str, str] | None = None  # (airport, pickup time) searched
        self.draft_unpicked: list[str] | None = None  # None until an itinerary has been built

    # ------------------------------------------------------------------------------ bags
    def set_fees(self, fees: dict) -> None:
        for kind in BAG_FEES:
            if fees.get(kind) is not None:
                value = float(fees[kind])
                if not 0 <= value <= 500:
                    raise ValueError("A bag fee must be between $0 and $500.")
                self.fees[kind] = value

    def bag_cost(self, leg: dict) -> float:
        """Estimated fees for the whole group, one direction, on this flight."""
        needs = BAG_NEEDS[self.form.get("bags") or "carry_on"]
        included = leg.get("bags") or {}  # unknown counts as nothing included
        each = sum(max(0, need - (included.get(kind) or 0)) * self.fees[kind]
                   for kind, need in zip(("carry_on", "checked"), needs))
        return round(each * self.people, 2)

    # ------------------------------------------------------------------------- searching
    def search(self) -> None:
        f = self.form
        place = f"{f['city_state']} {f['zip']}"
        self.venue = geo.locate(
            f"{f['street']}, {place}" if f.get("street") else "",
            f"{f['facility']}, {f['city_state']}", place, f["city_state"], fetch=self.geo_fetch)
        self.campus = geo.locate(self.club["home_city"], fetch=self.geo_fetch)
        self.mileage = geo.drive(self.venue, [self.campus], self.geo_fetch)[0]
        if hasattr(self.fetch, "venue"):  # sample data places itself around the venue
            self.fetch.venue, self.fetch.city = self.venue, f["city_state"].split(",")[0]

        if f["travel_mode"] == "fly":
            self._try("flights", self._search_flights)
            self.messages.setdefault("cars", "Pick a flight first: the rental is at that airport.")
        elif f["travel_mode"] == "drive_rental":
            self._try("cars", lambda: self._search_cars(self.club["home_city"], self.campus,
                                                        self.club["home_city"], False, "09:00"))
        if f["lodging"] == "hotel":
            if self.nights:
                self._try("hotels", self._search_hotels)
            else:
                self.messages["hotels"] = "You leave and return the same day, so no hotel is needed."

    def _try(self, section: str, search) -> None:
        """One failed search shouldn't hide the others."""
        try:
            search()
        except Exception as e:
            self.messages[section] = f"Search failed: {e}"

    def _moment(self, which: str) -> datetime:
        return datetime.fromisoformat(f"{self.form[which + '_date']}T{self.form[which + '_time']}")

    def _search_flights(self) -> None:
        home = self.club["home_airport"]
        airports = geo.nearby_airports(self.venue)
        drives = geo.drive(self.venue, [(a["lat"], a["lon"]) for a in airports], self.geo_fetch)
        self.flights = []
        for a, d in zip(airports, drives):
            if a["iata"] == home:
                continue
            arrive_by = self._moment("start") - timedelta(hours=d["hours"] + 1)
            res = research_flights(home, a["iata"], self.depart, self.back, self.people,
                                   fetch=self.fetch, limit=200, with_return=False, with_tokens=True,
                                   keep=lambda leg, by=arrive_by: when(leg["arrives"]) <= by)
            for i, o in enumerate(res["options"]):
                self.flights.append({
                    **o, "id": f"{a['iata']}-{i}", "airport": a["iata"], "airport_name": a["name"],
                    "airport_point": (a["lat"], a["lon"]), "price": o["total"], "miles": d["miles"],
                    "approx": d["approx"], "drive_hours": d["hours"],
                    "trips": 2 * self.guess_vehicles, "url": res["verify_url"]})
        if not self.flights:
            only_home = all(a["iata"] == home for a in airports)
            self.messages["flights"] = (
                f"The closest airport to the venue is {home}, your home airport. Choose driving instead."
                if only_home else "No flight lands in time. Try arriving a day earlier.")

    def _search_hotels(self) -> None:
        found = find_hotels_near(self.venue, self.depart, self.back, self.rooms,
                                 self.people, self.fetch)
        drives = geo.drive(self.venue, [(h["property"]["latitude"], h["property"]["longitude"])
                                        for h in found], self.geo_fetch)
        days = (date.fromisoformat(self.form["end_date"])
                - date.fromisoformat(self.form["start_date"])).days + 1
        self.hotels = [{
            "id": str(h["hotel_id"]), "name": h["property"]["name"],
            "price": round(h["property"]["priceBreakdown"]["grossPrice"]["value"], 2),
            "miles": d["miles"], "approx": d["approx"], "trips": 2 * days * self.guess_vehicles,
            "review_score": h["property"].get("reviewScore"), "rooms": self.rooms,
            "nights": self.nights, "raw": h,
        } for h, d in zip(found, drives)]
        if not self.hotels:
            self.messages["hotels"] = "No well-reviewed hotels found for these dates."

    def _hotel_details(self, hotel: dict) -> None:
        stored = next(h for h in self.hotels if h["id"] == hotel["id"])
        if "rate_per_night" not in stored:
            try:
                d = hotel_option(stored["raw"], self.depart, self.back, self.rooms, self.people, self.fetch)
            except Exception as e:  # not stored, so the details are asked for again next time
                hotel["detail_error"] = str(e)
                hotel["rate_per_night"] = round(stored["price"] / self.nights / self.rooms, 2)
            else:
                stored.update({k: v for k, v in d.items() if k not in ("name", "total")})
        hotel.update({k: v for k, v in stored.items() if k not in ("raw", "price", "miles")})

    def _search_cars(self, place: str, anchor: tuple[float, float], city_state: str,
                     at_airport_possible: bool, pickup_time: str) -> None:
        same_day = self.depart == self.back
        listings = search_listings(place, self.depart, self.back, self.people, pickup_time,
                                   "23:00" if same_day else pickup_time,
                                   driver_age=YOUNGEST_DRIVER, fetch=self.fetch,
                                   near=anchor if at_airport_possible else None)
        state = city_state.split(",")[-1].strip()
        miles: dict[str, float | None] = {}
        points: dict[str, tuple[float, float]] = {}
        for o in listings:
            name = o["pickup_location"] or ""
            o["at_airport"] = at_airport_possible and (
                (o["pickup_detail"] or "").lower() in AIRPORT_PICKUPS or "airport" in name.lower())
            if o["at_airport"] or name in miles or name in points:
                continue
            try:
                points[name] = geo.locate(*_counter_queries(name, state), fetch=self.geo_fetch)
            except Exception:
                miles[name] = None
        for name, d in zip(points, geo.drive(anchor, list(points.values()), self.geo_fetch)):
            miles[name] = d["miles"]
        self.cars = [{
            **o, "id": f"c{i}", "price": o["total"],
            "miles": 0.0 if o["at_airport"] else miles.get(o["pickup_location"] or ""),
            "approx": not o["at_airport"], "trips": 2 * o["vehicles_needed"],
            "enough_drivers": o["vehicles_needed"] <= len(self.drivers),
        } for i, o in enumerate(listings)]
        if not self.cars:
            self.messages["cars"] = "No matching rental vehicles found."
        else:
            self.messages.pop("cars", None)

    def _best_cars(self, rate: float) -> list[dict]:
        """One listing per form vehicle type: Enterprise's if it has one, else the best score.
        Only drivable ones if any are."""
        pool = [c for c in self.cars if c["enough_drivers"]] or self.cars
        best: dict[str, dict] = {}
        for c in sorted(rank(pool, rate), key=lambda c: not _enterprise(c)):  # stable sort
            best.setdefault(c["vehicle_type"], c)
        return rank([best[t] for t in TYPES if t in best], rate)[:TOP]

    # --------------------------------------------------------------------------- showing
    def view(self, rate: float = DEFAULT_RATE) -> dict:
        rate = max(0.0, min(float(rate), 10.0))
        self._check_ways_home(rate)
        flights = rank(self._all("flight"), rate)[:TOP]
        hotels = rank(self.hotels, rate)[:TOP]
        for h in hotels:
            self._hotel_details(h)
        cars = self._best_cars(rate)
        suggested = {"flight": flights[0]["id"] if flights else None,
                     "car": next((c["id"] for c in cars if _enterprise(c)),
                                 cars[0]["id"] if cars else None), "hotel": None}
        returns = self._ranked_returns()
        suggested["return"] = returns[0]["id"] if returns else None
        if hotels:
            pool = hotels
            if self.form.get("breakfast", True):
                pool = [h for h in hotels if h.get("breakfast_included")] or hotels
            suggested["hotel"] = pool[0]["id"]
        messages = dict(self.messages)
        if flights and not self.form.get("days_after"):
            messages["flights"] = (
                "You fly home the day it ends, so prices include each airline's cheapest flight home "
                "that is late enough." + (" Ones marked \"from\" could not be checked."
                                          if any(f["basis"] == "from" for f in flights) else ""))
        if self.cars and not any(c["enough_drivers"] for c in self.cars):
            messages["cars"] = (f"Not enough approved drivers: only {len(self.drivers)} are going. "
                                "Add an approved driver or change the group.")
        shown = {"flight": flights, "hotel": hotels, "car": cars}
        for key, chosen in self.picks.items():  # a pick stays visible if the ranking moves
            if key == "return" or not chosen or any(o["id"] == chosen for o in shown[key]):
                continue
            extra = next(o for o in rank(self._all(key), rate) if o["id"] == chosen)
            if key == "hotel":
                self._hotel_details(extra)
            shown[key].append(extra)
        return {
            "rate": rate,
            "dates": {"depart": self.depart.isoformat(), "back": self.back.isoformat(),
                      "nights": self.nights},
            "deadline": check_deadline(self.depart, self.today),
            "mileage": {"miles": self.mileage["miles"], "hours": round(self.mileage["hours"], 1)},
            "flights": [_public(o) for o in flights], "hotels": [_public(o) for o in hotels],
            "cars": [_public(o) for o in cars], "returns": returns, "bag_fees": dict(self.fees),
            "picks": dict(self.picks), "suggested": suggested, "messages": messages,
            "sections": {"flights": self.form["travel_mode"] == "fly",
                         "cars": self.form["travel_mode"] != "drive_own",
                         "hotels": self.form["lodging"] == "hotel"},
        }

    # ----------------------------------------------------------------------- the way home
    def _late_enough(self, legs: list[dict], flight: dict) -> list[dict]:
        if self.form.get("days_after"):
            return legs
        # leaving the day it ends: allow time to get from the venue to the airport
        after = self._moment("end") + timedelta(hours=flight["drive_hours"] + 2)
        return [leg for leg in legs if when(leg["departs"]) >= after]

    def _cheapest_home(self, legs: list[dict]) -> dict:
        return min(legs, key=lambda r: r["rate_per_ticket"] * self.people + self.bag_cost(r))

    def _check_ways_home(self, rate: float) -> None:
        """A listed fare assumes the airline's cheapest flight home, which may leave before the
        tournament ends. Excluding those can only raise a price, so look up an airline only
        when one of its flights is about to be shown (one request per airline per airport)."""
        if self.form.get("days_after"):
            return
        while self.return_checks < MAX_RETURN_CHECKS:
            unchecked = next((o for o in rank(self._all("flight"), rate)[:TOP]
                              if o["basis"] == "from"
                              and (o["airport"], o["airline"]) not in self.airline_home), None)
            if unchecked is None:
                return
            self._check_way_home(next(f for f in self.flights if f["id"] == unchecked["id"]))

    def _check_way_home(self, flight: dict) -> None:
        key = (flight["airport"], flight["airline"])
        self.return_checks += 1
        try:
            listed = return_flights(flight["next_token"], self.fetch)
        except Exception:
            listed = []
        if not listed:  # an error or an empty answer says nothing about the schedule
            self.airline_home[key] = {"failed": True}  # keep the starting fare, marked "from"
            return
        legs = self._late_enough(listed, flight)
        if not legs:
            self.airline_home[key] = {"none": True}
            return
        back = self._cheapest_home(legs)
        self.airline_home[key] = {"extra": max(0, back["rate_per_ticket"] - flight["rate_per_ticket"]),
                                  "back": back}
        self.exact_home[flight["id"]] = {"rate": back["rate_per_ticket"], "back": back}

    def _priced(self, flight: dict) -> dict:
        """A flight at its best-known round-trip price. `basis` says how sure that is:
        checked (looked up), estimated (from the same airline), from (listed starting fare)."""
        listed, rate, back, basis = flight["rate_per_ticket"], flight["rate_per_ticket"], None, "from"
        if not self.form.get("days_after"):
            exact = self.exact_home.get(flight["id"])
            airline = self.airline_home.get((flight["airport"], flight["airline"]), {})
            if exact:
                rate, back, basis = exact["rate"], exact["back"], "checked"
            elif "back" in airline:
                rate, back, basis = listed + airline["extra"], airline["back"], "estimated"
            elif airline.get("none"):
                basis = "no_return"
        total = rate * self.people
        return {**flight, "rate_per_ticket": rate, "from_rate": listed, "total": total, "price": total,
                "basis": basis, "likely_back": back,
                "bag_cost": round(self.bag_cost(flight) + self.bag_cost(back or flight), 2)}

    def _ranked_returns(self) -> list[dict]:
        """Cheapest including bags. `bag_cost` here is the round trip with this way home."""
        flight = self._chosen("flight")
        if not flight:
            return []
        there = self.bag_cost(flight)
        ranked = sorted(({**r, "bag_cost": round(there + self.bag_cost(r), 2)} for r in self.returns),
                        key=lambda r: r["rate_per_ticket"] * self.people + r["bag_cost"])
        return ranked[:TOP] + [r for r in ranked[TOP:] if r["id"] == self.picks["return"]]

    # --------------------------------------------------------------------------- picking
    def _all(self, category: str) -> list[dict]:
        if category == "flight":
            return [self._priced(f) for f in self.flights]
        return {"hotel": self.hotels, "car": self.cars}[category]

    def _chosen(self, category: str) -> dict | None:
        return next((o for o in self._all(category) if o["id"] == self.picks[category]), None)

    def _return_leg(self) -> dict | None:
        i = self.picks["return"]
        return self.returns[i] if i is not None and i < len(self.returns) else None

    def pick(self, category: str, option_id: str) -> None:
        if category == "return":
            i = int(option_id)
            if not 0 <= i < len(self.returns):
                raise ValueError("Unknown return flight")
            self.picks["return"] = i
            return
        if category not in ("flight", "hotel", "car"):
            raise ValueError(f"Unknown category {category!r}")
        option = next((o for o in self._all(category) if o["id"] == option_id), None)
        if option is None:
            raise ValueError("That option is no longer in the results")
        again = self.picks[category] == option_id
        self.picks[category] = option_id
        if category == "hotel":
            self._hotel_details(dict(option))
        if category == "flight":
            self._after_flight(option, again)

    def _after_flight(self, flight: dict, again: bool) -> None:
        def returns():
            legs = self._late_enough(return_flights(flight["next_token"], self.fetch), flight)
            if legs and not self.form.get("days_after"):
                back = self._cheapest_home(legs)
                self.exact_home[flight["id"]] = {"rate": back["rate_per_ticket"], "back": back}
            self.returns = [{**leg, "id": i} for i, leg in enumerate(legs)]
            if legs:
                self.messages.pop("returns", None)
            else:
                self.messages["returns"] = "No return flight leaves late enough. Try staying a day longer."

        if not (again and self.returns):  # clicking the same flight keeps the way home
            self.picks["return"], self.returns = None, []
            self._try("returns", returns)

        wanted = flight["airport"], when(flight["arrives"]).strftime("%H:%M")

        def cars():
            # By airport code: Booking.com does not know some official airport names.
            self._search_cars(wanted[0], flight["airport_point"], self.form["city_state"],
                              True, wanted[1])
            self._cars_for = wanted  # only after success, so a failure is retried

        if self._cars_for != wanted:
            same_airport = self._cars_for and self._cars_for[0] == wanted[0]
            before = self._chosen("car") if same_airport else None
            self.picks["car"], self.cars, self._cars_for = None, [], None
            self._try("cars", cars)
            if before:
                self.picks["car"] = next(
                    (c["id"] for c in self.cars if _listing(c) == _listing(before)), None)

    # --------------------------------------------------------------------------- totals
    def _prices(self, paperwork: dict, confirmed: dict) -> dict:
        flight, back = self._chosen("flight"), self._return_leg()
        hotel, car = self._chosen("hotel"), self._chosen("car")
        out = {"registration": 0.0, "lodging": 0.0, "transport": 0.0, "flights": 0.0, "bags": 0.0,
               "ticket_rate": None, "hotel_rate": None, "car_price": None}
        if paperwork.get("registration_fee_type") in ("online", "cash"):
            out["registration"] = float(paperwork.get("registration_fee_amount") or 0)
        if flight:
            out["ticket_rate"] = float(confirmed.get("ticket_rate")
                                       or (back or flight)["rate_per_ticket"])
            out["flights"] = round(out["ticket_rate"] * self.people, 2)
            home = back or flight.get("likely_back") or flight
            out["bags"] = round(self.bag_cost(flight) + self.bag_cost(home), 2)
        if hotel:
            hotel = dict(hotel)
            self._hotel_details(hotel)
            out["hotel_rate"] = float(confirmed.get("hotel_rate") or hotel["rate_per_night"])
            out["lodging"] = round(out["hotel_rate"] * self.rooms * self.nights, 2)
        if car:
            out["car_price"] = float(confirmed.get("car_price") or car["price_per_vehicle"])
            out["transport"] = round(out["car_price"] * car["vehicles_needed"], 2)
        return out

    def quote(self, paperwork: dict | None = None, confirmed: dict | None = None) -> dict:
        prices = self._prices(paperwork or {}, confirmed or {})
        parts = {k: prices[k] for k in ("registration", "lodging", "transport", "flights")}
        semester = budget.current_semester(self.depart)
        bags = prices["bags"]
        out = {**parts, "bags": bags, "total": round(sum(parts.values()) + bags, 2),
               "semester": semester}
        try:
            check = trip_cost(self.budget_path, semester, self.form["tournament_name"],
                              reserve=self.reserve, **{**parts, "flights": parts["flights"] + bags})
            cash = budget.can_afford(self.budget_path, out["total"], self.reserve, semester,
                                     self.form["tournament_name"])
        except (ValueError, OSError) as e:
            return {**out, "affordable": None, "problem": str(e)}
        return {**out, "affordable": check["affordable"], "funds_answer": check["funds_answer"],
                "remaining_after": check["remaining_after"], "cash_on_hand": cash["cash_on_hand"],
                "covered_by_cash_on_hand": cash["covered_by_cash_on_hand"]}

    def unpicked(self) -> list[str]:
        mode, missing = self.form["travel_mode"], []
        if mode == "fly":
            missing += [label for key, label in (("flight", "flight"), ("return", "return flight"))
                        if self.picks[key] is None]
        if mode != "drive_own" and self.picks["car"] is None:
            missing.append("car")
        if self.form["lodging"] == "hotel" and self.nights and self.picks["hotel"] is None:
            missing.append("hotel")
        return missing

    # ------------------------------------------------------------------------- paperwork
    def vehicle_count(self, paperwork: dict) -> int:
        car = self._chosen("car")
        if car:
            return car["vehicles_needed"]
        return int(paperwork.get("own_vehicles") or self.guess_vehicles)

    def itinerary(self, paperwork: dict, confirmed: dict) -> dict:
        """Write the draft and roster, and put the draft up for review."""
        f, mode = self.form, self.form["travel_mode"]
        flight, back = self._chosen("flight"), self._return_leg()
        hotel, car = self._chosen("hotel"), self._chosen("car")
        if hotel:
            hotel = dict(hotel)
            self._hotel_details(hotel)
        prices, quote = self._prices(paperwork, confirmed), self.quote(paperwork, confirmed)
        roster = build_roster(self.budget_path, f["going"])
        roster_file = write_roster(roster["roster"], str(self.folder / "travel_roster.txt"))
        vehicles = self.vehicle_count(paperwork)
        drivers = pick_drivers(self.budget_path, f["going"], vehicles)
        unconfirmed = []

        def prefilled(key: str, value: str | None) -> str | None:
            if paperwork.get(key):
                return _clock(_time(paperwork[key]))
            if value:
                unconfirmed.append(key)
            return value

        trip = {
            "destination_facility": f["facility"], "destination_city_state": f["city_state"],
            "destination_zip": f["zip"], "competition_type": f["competition_type"],
            "departure_date": self.depart.isoformat(), "return_date": self.back.isoformat(),
            "departure_time": prefilled("departure_time", flight and when(flight["departs"]).strftime("%I:%M %p").lstrip("0")),
            "return_time": prefilled("return_time", back and when(back["arrives"]).strftime("%I:%M %p").lstrip("0")),
            "excused_absences": paperwork.get("excused_absences"),
            "roster_file": roster_file, "funds_answer": quote.get("funds_answer"),
            "registration_fee_type": paperwork.get("registration_fee_type"),
            "registration_fee_amount": prices["registration"] or None,
            "registration_fee_url": paperwork.get("registration_fee_url"),
            "registration_fee_comments": paperwork.get("registration_fee_comments"),
            "lodging_type": f["lodging"], "overnight_details": paperwork.get("overnight_details"),
            "mileage": f"{self.mileage['miles']:.0f} miles (one way)",
            "transport_types": TRANSPORT[mode],
        }
        if f["lodging"] == "hotel" and hotel:
            trip.update({
                "hotel_name": hotel["name"], "hotel_address": hotel.get("address"),
                "hotel_phone": paperwork.get("hotel_phone"),
                "hotels_com_link": paperwork.get("hotels_com_link"),
                "check_in_date": self.depart.isoformat(), "nights": self.nights,
                "rate_per_night": prices["hotel_rate"], "room_type": hotel.get("room_type"),
                "rooms": self.rooms, "reservation_names": paperwork.get("reservation_names")})
            if not confirmed.get("hotel_rate"):
                unconfirmed.append("rate_per_night")
        if mode != "fly" or car:
            trip.update({"gas_reimbursement": GAS.get(paperwork.get("gas_reimbursement")),
                         "vehicles": vehicles, "drivers": drivers["drivers"],
                         "rental_vehicle_type": car and car["vehicle_type"]})
        if flight:
            trip.update({
                "airline": flight["airline"], "ticket_rate": prices["ticket_rate"],
                "departing_flight": flight["flight_numbers"],
                "returning_flight": back and back["flight_numbers"]})
            if not confirmed.get("ticket_rate"):
                unconfirmed.append("ticket_rate")
            if prices["bags"]:
                trip["transport_comments"] = (
                    f"Estimated airline bag fees: {money(prices['bags'])} for {self.people} people, "
                    "round trip. Counted in the funds check, not in the rate per ticket.")
        trip["unconfirmed"] = unconfirmed

        text = build_itinerary(trip, self.club, self.today)
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "itinerary.md").write_text(text, encoding="utf-8")
        review.request_review(str(self.folder / "review.json"), text)

        self.draft_unpicked = self.unpicked()
        self.draft_quote = quote
        warnings = ([f"Not picked yet: {', '.join(self.draft_unpicked)}."]
                    if self.draft_unpicked else [])
        deadline = check_deadline(self.depart, self.today)
        if deadline["too_late"]:
            warnings.append(f"The submission deadline was {deadline['submission_deadline']}.")
        if mode != "fly" or car:
            if not drivers["enough_drivers"]:
                warnings.append(f"Not enough approved drivers: {drivers['missing_drivers']} short.")
        if roster["not_players"]:
            warnings.append("Left off the roster (coaches are never listed): "
                            + ", ".join(roster["not_players"]) + ".")
        return {"text": text, "warnings": warnings,
                "todos": [line.lstrip("- ") for line in text.splitlines() if "TODO: verify" in line],
                "status": review.PENDING, "unpicked": self.draft_unpicked,
                "booking": self.booking_steps(paperwork, confirmed)}

    def _text(self) -> str:
        return (self.folder / "itinerary.md").read_text(encoding="utf-8")

    def approve(self) -> dict:
        """The "Looks good" button is the treasurer saying 'approve'. Refused unless the draft
        was built with everything the trip needs already picked."""
        if self.draft_unpicked is None:
            return {"status": review.DRAFT, "final": False, "error": "Create the itinerary first."}
        if self.draft_unpicked:
            return {"status": review.PENDING, "final": False,
                    "error": f"Pick the {', '.join(self.draft_unpicked)}, "
                             "then press Create itinerary again."}
        out = review.approve(str(self.folder / "review.json"), self._text(), "approve")
        if out["final"]:
            q = self.draft_quote
            costs = {**q, "flights": q["flights"] + q["bags"]}
            note = "Added on approval. Other = player airfare + bag fees." if costs["flights"] else None
            try:
                out["budget_row"] = budget.add_proposed(
                    self.budget_path, q["semester"], self.form["tournament_name"], self.depart,
                    costs, note)
            except (OSError, KeyError, ValueError) as e:  # e.g. workbook open in Excel on Windows
                out["budget_error"] = f"Approved, but the budget was not updated: {e}"
        return out

    def request_changes(self, section: int, note: str) -> dict:
        return review.request_changes(str(self.folder / "review.json"), self._text(), section, note)

    # --------------------------------------------------------------------------- booking
    def booking_steps(self, paperwork: dict, confirmed: dict) -> list[dict]:
        """What to buy, where, once the school has approved the trip."""
        flight, back = self._chosen("flight"), self._return_leg()
        hotel, car = self._chosen("hotel"), self._chosen("car")
        prices, steps = self._prices(paperwork, confirmed), []
        link = str(paperwork.get("registration_fee_url") or "").strip()
        if prices["registration"] and link:
            if not link.lower().startswith(("http://", "https://")):
                link = "https://" + link  # never turn typed text into a script link
            steps.append({"title": "Registration fee", "url": link,
                          "steps": [f"Pay {money(prices['registration'])}."]})
        if flight:
            lines = [f"Departing {flight['airline']} {flight['flight_numbers']}: {_plain(flight['departs'])}"]
            lines.append(f"Returning {back['airline']} {back['flight_numbers']}: {_plain(back['departs'])}"
                         if back else "Returning flight: not picked yet")
            lines.append(f"{self.people} passengers, about {money(prices['ticket_rate'])} each.")
            if prices["bags"]:
                lines.append(f"Add bags while booking: about {money(prices['bags'])} for the group, "
                             "both ways. Paying at the airport usually costs more.")
            steps.append({"title": f"Flights to {flight['airport']}", "url": flight["url"], "steps": lines})
        if hotel:
            h = dict(hotel)
            self._hotel_details(h)
            url = hotels_com_url(h["name"], h.get("address"), self.form["city_state"],
                                 self.depart, self.back, self.rooms, self.people)
            steps.append({"title": f"Hotel: {h['name']} (on hotels.com)", "url": url, "steps": [
                h.get("address") or "Address: check the listing",
                f"{self.rooms} x {h.get('room_type') or 'room'}, check in {self.depart}, "
                f"{self.nights} night(s), about {money(prices['hotel_rate'])} per room per night.",
                "Check the dates and room count on the page. If the hotel is missing, clear the "
                "property-name filter and look for the address."]})
        if car:
            where = (flight["airport_name"] if flight and car["at_airport"]
                     else car["pickup_location"] or self.club["home_city"])
            drivers = pick_drivers(self.budget_path, self.form["going"], car["vehicles_needed"])
            steps.append({"title": "Rental vehicles (on enterprise.com)",
                          "url": "https://www.enterprise.com/en/car-rental.html", "steps": [
                f"Pick up near {where} on {self.depart}, return on {self.back}.",
                f"{car['vehicles_needed']} x {car['vehicle_type']}. "
                f"Drivers: {', '.join(drivers['drivers']) or 'none approved yet'}.",
                f"Price seen: {money(prices['car_price'])} per vehicle, listed by {car['supplier']} "
                + ("on Booking.com. Check it on enterprise.com." if _enterprise(car)
                   else "(not Enterprise, so Enterprise's price will differ).")]})
        return steps

    def summary_for_chat(self, rate: float = DEFAULT_RATE) -> dict:
        """The shown results in a few words each, so Claude can answer questions about them."""
        v = self.view(rate)
        words = {
            "flight": lambda o: (
                f"{o['airline']} {o['flight_numbers']} to {o['airport']}, ${o['price']:,.0f} "
                f"fares ({o['basis']}) plus about ${o['bag_cost']:,.0f} bag fees, airport "
                f"{o['miles']} mi from venue"),
            "return": lambda o: (
                f"{o['airline']} {o['flight_numbers']}, leaves {_plain(o['departs'])}, "
                f"${o['rate_per_ticket']:,.0f} per person round trip"),
            "hotel": lambda o: f"{o['name']}, ${o['price']:,.0f} stay, {o['miles']} mi from venue",
            "car": lambda o: (
                f"{o['vehicles_needed']} x {o['vehicle_type']} ({o['supplier']}), "
                f"${o['price']:,.0f}, counter {o['miles']} mi away"),
        }
        out, picked = {}, {}
        for key, say in words.items():  # same order as the cards on screen
            shown = v[key + "s"]
            out[key + "s"] = [say(o) for o in shown]
            picked[key] = next((say(o) for o in shown if o["id"] == v["picks"][key]), None)
        return {**out, "picked": picked}
