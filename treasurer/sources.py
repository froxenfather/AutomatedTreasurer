"""Where travel prices come from: live RapidAPI (cached) or made-up sample data.

Both are `fetch(host, path, **params)` functions, the shape the research modules expect.
Sample data is used when there is no RAPIDAPI_KEY (or DEMO=1), so the screens can be built
and tried without spending API quota. Every sample name says "Sample".
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import research

CACHE_SECONDS = 3600


def demo_mode() -> bool:
    return os.environ.get("DEMO") == "1" or not os.environ.get("RAPIDAPI_KEY")


_live: dict = {}  # one cached fetcher per folder, so it remembers empty answers across plans


def get_fetch(cache_dir: str = os.path.join("output", "cache")):
    if demo_mode():
        return SampleData()
    if cache_dir not in _live:
        _live[cache_dir] = cached(research.rapid_get, cache_dir)
    return _live[cache_dir]


def cached(fetch, folder: str, ttl: float = CACHE_SECONDS):
    """Reuse an answer for an hour, so repeat searches don't use up the free quota."""
    empties: dict[str, int] = {}

    def get(host: str, path: str, **params):
        key = hashlib.sha256(json.dumps([host, path, params], sort_keys=True).encode()).hexdigest()
        file = Path(folder) / f"{key[:32]}.json"
        if file.exists() and time.time() - file.stat().st_mtime < ttl:
            return json.loads(file.read_text(encoding="utf-8"))
        result = fetch(host, path, **params)
        if "data" not in result and result.get("message"):  # e.g. over quota, or not subscribed
            raise RuntimeError(f"The travel API said: {result['message']}")
        found = (result.get("data") or {})
        empty = isinstance(found, dict) and "itineraries" in found and not any(
            (found["itineraries"] or {}).values())
        if empty:  # often a hiccup, so it is retried; three in a row means there is nothing
            empties[key] = empties.get(key, 0) + 1
        if found and (not empty or empties[key] >= 3):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(result), encoding="utf-8")
        return result
    return get


class SampleData:
    """Made-up answers in the real APIs' shapes. The planner sets `venue` and `city`."""

    venue = (39.75, -105.22)
    city = "Golden"

    def __call__(self, host: str, path: str, **p):
        name = path.rsplit("/", 1)[-1]
        return getattr(self, "_" + name)(p)

    # flights ------------------------------------------------------------------------------
    @staticmethod
    def _flight(day: date, hour: int, minute: int, number: str, price: int, bags: int,
                origin: str, dest: str) -> dict:
        leaves = datetime(day.year, day.month, day.day, hour, minute)
        lands = leaves + timedelta(minutes=125)
        fmt = "%d-%m-%Y %I:%M %p"
        return {"departure_time": leaves.strftime(fmt), "arrival_time": lands.strftime(fmt),
                "duration": {"raw": 125, "text": "2 hr 5 min"}, "stops": 0, "price": price,
                "bags": {"carry_on": bags, "checked": 0},
                "flights": [{"airline": "Sample Air", "flight_number": number}],
                "next_token": f"sample|{origin}|{dest}|{price}"}

    def _searchFlights(self, p):
        day, extra = date.fromisoformat(p["outbound_date"]), sum(map(ord, p["arrival_id"])) % 40
        self.return_date = date.fromisoformat(p["return_date"])
        plan = [(6, 10, 179, 0), (8, 30, 214, 1), (11, 0, 239, 1), (13, 15, 197, 0),
                (16, 0, 262, 1), (19, 30, 168, 0)]
        flights = [self._flight(day, h, m, f"SA {101 + i}", price + extra, bags,
                                p["departure_id"], p["arrival_id"])
                   for i, (h, m, price, bags) in enumerate(plan)]
        for f in flights:
            f["next_token"] += f"|{p['return_date']}|{f['bags']['carry_on']}"
        return {"data": {"itineraries": {"topFlights": flights[:3], "otherFlights": flights[3:]}}}

    def _getNextFlights(self, p):
        _, origin, dest, price, back, bags = p["next_token"].split("|")
        day, price = date.fromisoformat(back), int(price)
        plan = [(7, 5, 0), (12, 40, 12), (17, 20, 25), (21, 45, 0)]
        flights = [self._flight(day, h, m, f"SA {201 + i}", price + more, int(bags), dest, origin)
                   for i, (h, m, more) in enumerate(plan)]
        return {"data": {"itineraries": {"topFlights": flights, "otherFlights": []}}}

    # hotels -------------------------------------------------------------------------------
    HOTELS = [("A", 172, 0.4), ("B", 129, 3.1), ("C", 108, 8.5), ("D", 96, 16.0),
              ("E", 151, 1.6), ("F", 118, 5.2), ("G", 205, 0.2), ("H", 89, 24.0)]

    def _searchDestination(self, p):
        if "term" in p:  # car rental location search
            return {"data": [{"coordinates": {"latitude": self.venue[0], "longitude": self.venue[1]},
                              "name": p["term"]}]}
        return {"data": [{"dest_id": "sample", "search_type": "city"}]}

    def _searchHotels(self, p):
        nights = max((date.fromisoformat(p["departure_date"])
                      - date.fromisoformat(p["arrival_date"])).days, 1)
        rooms = p.get("room_qty", 1)
        return {"data": {"hotels": [{
            "hotel_id": i + 1,
            "property": {"name": f"Sample Inn {letter}", "reviewScore": 7.5 + (i % 4) / 2,
                         "latitude": self.venue[0] + miles / 69, "longitude": self.venue[1],
                         "priceBreakdown": {"grossPrice": {"value": rate * nights * rooms}}},
        } for i, (letter, rate, miles) in enumerate(self.HOTELS)]}}

    def _searchHotelsByCoordinates(self, p):
        hotels = self._searchHotels(p)["data"]["hotels"] if p.get("page_number", 1) == 1 else []
        return {"data": {"result": [{
            "hotel_id": h["hotel_id"], "hotel_name": h["property"]["name"],
            "latitude": h["property"]["latitude"], "longitude": h["property"]["longitude"],
            "review_score": h["property"]["reviewScore"],
            "composite_price_breakdown": {"gross_amount": h["property"]["priceBreakdown"]["grossPrice"]},
        } for h in hotels]}}

    def _getHotelDetails(self, p):
        i = p["hotel_id"]
        return {"data": {"address": f"{i}00 Sample Street", "city_trans": self.city, "zip": "00000",
                         "hotel_include_breakfast": i % 2,
                         "block": [{"room_name": "Two Queen Room"}]}}

    # cars ---------------------------------------------------------------------------------
    def _searchCarRentals(self, p):
        days = max((date.fromisoformat(p["drop_off_date"])
                    - date.fromisoformat(p["pick_up_date"])).days, 1)
        downtown = f"{self.city} - Main Street"
        airport = f"Sample Airport counter, {self.city} Airport"
        rows = [("small car", 5, 44, airport, "In Terminal"), ("small car", 5, 36, downtown, "Downtown"),
                ("medium car", 5, 49, airport, "In Terminal"), ("minivan", 7, 78, airport, "Shuttle Bus"),
                ("minivan", 7, 66, downtown, "Downtown"), ("SUV", 7, 92, airport, "In Terminal"),
                ("minivan", 12, 128, airport, "Shuttle Bus")]
        return {"data": {"content": {"items": [{"type": "CAR_CARD", "content": {
            "title": "Sample vehicle", "subtitle": f"or similar {kind}", "specs": f"{seats} seats",
            "supplier": {"name": "Sample Rentals"},
            "pricing": {"finalPriceDisplay": f"${rate * days}"},
            "location": {"pickup": {"location": where, "detail": detail}},
            "badges": [],
        }} for kind, seats, rate, where, detail in rows]}}}
