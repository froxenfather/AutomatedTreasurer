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


def _stops(o: dict) -> int:
    """The API's `stops` can say 0 for a connection, so count the layovers and flights too."""
    return max(o.get("stops") or 0, len(o.get("layovers") or []), len(o.get("flights") or []) - 1)


def _leg(o: dict) -> dict:
    fl = o["flights"]
    return {"airline": ", ".join(dict.fromkeys(f["airline"] for f in fl)),
            "flight_numbers": " + ".join(f["flight_number"] for f in fl),
            "departs": o["departure_time"], "arrives": o["arrival_time"],
            "stops": _stops(o), "duration": o["duration"]["text"],
            "layovers": [f"{x.get('airport_code')} {x.get('duration_label') or ''}".strip()
                         for x in o.get("layovers") or []],
            "self_transfer": bool(o.get("self_transfer")),  # you re-check in between flights
            "bags": o.get("bags")}  # {"carry_on": n, "checked": n} included in the fare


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
    return (o["price"], _stops(o), o["duration"]["raw"])


COMMON = {"travel_class": "ECONOMY", "adults": 1, "currency": "USD"}


def return_flights(next_token: str, fetch=None) -> list[dict]:
    """Return legs for one outbound flight, cheapest first. `rate_per_ticket` is the whole
    round-trip fare for that outbound + return pair."""
    rit = _search(fetch or research.rapid_get, "/api/v1/getNextFlights", next_token=next_token, **COMMON)
    returns = sorted(rit.get("topFlights", []) + rit.get("otherFlights", []), key=_by_price)
    return [{**_leg(o), "rate_per_ticket": o["price"]} for o in returns]


def research_flights(origin: str, destination: str, depart: date, return_date: date,
                     travelers: int, fetch=None, limit: int = 3, keep=None,
                     with_return: bool = True, with_tokens: bool = False) -> dict:
    """`keep(leg)` drops flights (e.g. ones that land too late) BEFORE the list is cut to
    `limit`. `with_tokens` adds the token `return_flights` needs; it is long, so it is off for
    the chat agent."""
    fetch = fetch or research.rapid_get
    common = COMMON
    it = _search(fetch, departure_id=origin, arrival_id=destination,
                 outbound_date=depart.isoformat(), return_date=return_date.isoformat(),
                 search_type="best", **common)
    found = it.get("topFlights", []) + it.get("otherFlights", [])
    if keep:
        found = [o for o in found if keep(_leg(o))]
    outbound = sorted(found, key=_by_price)[:limit]
    verify = ("https://www.google.com/travel/flights?q="
              + quote_plus(f"Flights from {origin} to {destination} on {depart} through {return_date}"))
    if not outbound:
        return ResearchResult("flight", [], None, "No flights found for these dates.",
                              "Google Flights (RapidAPI)", verify).to_dict()

    options = [{**_leg(o), "rate_per_ticket": o["price"], "total": o["price"] * travelers,
                "travelers": travelers, "returning_flight": None,
                **({"next_token": o.get("next_token")} if with_tokens else {})} for o in outbound]
    best_raw, best = outbound[0], options[0]
    why = (f"Cheapest round trip at ${best['rate_per_ticket']} per ticket"
           f" (${best['total']:,} for {travelers}), fewest stops among ties.")
    if with_return:
        returns = return_flights(best_raw["next_token"], fetch)
        if returns:
            best["returning_flight"] = {k: v for k, v in returns[0].items() if k != "rate_per_ticket"}
        else:
            why += " Return flight details were not available; check Google Flights."
    return ResearchResult(
        "flight", options, best, why, "Google Flights (RapidAPI)", verify,
        notes="Fares change quickly. Return flight shown only for the recommended option."
    ).to_dict()
