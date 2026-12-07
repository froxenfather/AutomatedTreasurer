"""3.4: shared shape for the live travel research tools (hotels, vehicles, flights, mileage).

Every tool returns a few options plus its own recommendation and why. The treasurer must
verify prices on the real site, so a result carries a `verify_url` where one applies.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field, asdict

# Public services ask for an identifying User-Agent. Keep it generic.
USER_AGENT = "AutomatedTreasurer-class-project/0.1"


@dataclass
class ResearchResult:
    category: str                 # "mileage" | "hotel" | "vehicle" | "flight"
    options: list[dict]
    recommendation: dict | None   # one of `options`, or None if there were none
    why: str
    source: str
    verify_url: str = ""
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def fetch_json(url: str, timeout: float = 15) -> dict | list:
    """GET a URL and parse JSON. Tests replace this with saved sample responses."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


BOOKING_HOST = "booking-com15.p.rapidapi.com"        # Booking.com by DataCrawler
FLIGHTS_HOST = "google-flights2.p.rapidapi.com"      # Google Flights by DataCrawler


def rapid_get(host: str, path: str, **params) -> dict:
    """Call a RapidAPI endpoint. One RAPIDAPI_KEY works for every API you are subscribed to.
    Tests pass their own `fetch(host, path, **params)` returning saved samples instead."""
    import os
    from urllib.parse import urlencode
    key = os.environ.get("RAPIDAPI_KEY")
    if not key:
        raise RuntimeError("RAPIDAPI_KEY is not set (put it in .env).")
    req = urllib.request.Request(f"https://{host}{path}?{urlencode(params)}",
                                 headers={"x-rapidapi-key": key, "x-rapidapi-host": host,
                                          "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        hint = " (subscribe to this API on RapidAPI)" if e.code in (401, 403) else ""
        raise RuntimeError(f"{host}{path} returned HTTP {e.code}{hint}") from None
