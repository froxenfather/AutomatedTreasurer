"""3.4 Flights via Google Flights by DataCrawler on RapidAPI.

One call lists outbound flights (the price shown is the round-trip fare per ticket); a second
call, for the recommended one only, lists its return flights.
"""
from __future__ import annotations

import time
from datetime import date
from urllib.parse import quote_plus

from . import research
from .research import FLIGHTS_HOST, ResearchResult

RETRY_SECONDS = 2


def _leg(o: dict) -> dict:
    fl = o["flights"]
    return {"airline": ", ".join(dict.fromkeys(f["airline"] for f in fl)),
            "flight_numbers": " + ".join(f["flight_number"] for f in fl),
            "departs": o["departure_time"], "arrives": o["arrival_time"],
            "stops": o.get("stops", 0), "duration": o["duration"]["text"]}


def _search(fetch, path: str = "/api/v1/searchFlights", tries: int = 3, **params) -> dict:
    """The API sometimes answers a valid search with no flights, then succeeds on the next call."""
    for i in range(tries):
        res = fetch(FLIGHTS_HOST, path, **params)
        it = (res.get("data") or {}).get("itineraries") or {}
        if it.get("topFlights") or it.get("otherFlights"):
            return it
        if i < tries - 1:
            time.sleep(RETRY_SECONDS)
    return {}


def _by_price(o: dict):
    return (o["price"], o.get("stops", 0), o["duration"]["raw"])


def research_flights(origin: str, destination: str, depart: date, return_date: date,
                     travelers: int, fetch=None) -> dict:
    fetch = fetch or research.rapid_get
    common = {"travel_class": "ECONOMY", "adults": 1, "currency": "USD"}
    it = _search(fetch, departure_id=origin, arrival_id=destination,
                 outbound_date=depart.isoformat(), return_date=return_date.isoformat(),
                 search_type="best", **common)
    outbound = sorted(it.get("topFlights", []) + it.get("otherFlights", []), key=_by_price)[:3]
    verify = ("https://www.google.com/travel/flights?q="
              + quote_plus(f"Flights from {origin} to {destination} on {depart} through {return_date}"))
    if not outbound:
        return ResearchResult("flight", [], None, "No flights found for these dates.",
                              "Google Flights (RapidAPI)", verify).to_dict()

    options = [{**_leg(o), "rate_per_ticket": o["price"], "total": o["price"] * travelers,
                "travelers": travelers, "returning_flight": None} for o in outbound]
    best_raw, best = outbound[0], options[0]
    rit = _search(fetch, "/api/v1/getNextFlights", next_token=best_raw["next_token"], **common)
    returns = sorted(rit.get("topFlights", []) + rit.get("otherFlights", []), key=_by_price)
    if returns:
        best["returning_flight"] = _leg(returns[0])
    why = (f"Cheapest round trip at ${best['rate_per_ticket']} per ticket"
           f" (${best['total']:,} for {travelers}), fewest stops among ties.")
    if not returns:
        why += " Return flight details were not available; check Google Flights."
    return ResearchResult(
        "flight", options, best, why, "Google Flights (RapidAPI)", verify,
        notes="Fares change quickly. Return flight shown only for the recommended option."
    ).to_dict()
