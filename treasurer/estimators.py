"""Cost estimators for flights, hotels and rental cars.

Every estimator returns an Estimate. Estimates are guidelines only: Mines requires
hotels.com / enterprise.com as the source of truth, so each result carries a
`verify_url` the treasurer uses for the manual cross-check.

Providers are swappable. `RoughEstimator` needs no API key (rule-of-thumb numbers,
low confidence). To add a live provider, subclass `Estimator` and register it in
`get_estimator()`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from datetime import date
from urllib.parse import quote_plus


@dataclass
class Estimate:
    category: str            # "flight" | "hotel" | "car"
    low: float               # USD
    high: float              # USD
    source: str              # which provider produced it
    confidence: str          # "low" | "medium"
    verify_url: str          # where to confirm the real price
    notes: str = ""
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class Estimator:
    name = "base"

    def flight(self, origin: str, destination: str, depart: date, return_: date, travelers: int) -> Estimate:
        raise NotImplementedError

    def hotel(self, city: str, check_in: date, check_out: date, rooms: int) -> Estimate:
        raise NotImplementedError

    def car(self, city: str, pickup: date, dropoff: date, vehicles: int) -> Estimate:
        raise NotImplementedError


class RoughEstimator(Estimator):
    """Rule-of-thumb numbers. Works offline; clearly labelled low confidence."""

    name = "rough-heuristic"

    # Very coarse per-person round-trip ranges from Denver (DEN). Edit freely.
    FLIGHT_RANGES = {"short": (200, 400), "medium": (300, 600), "long": (450, 900)}
    HOTEL_NIGHT = (110, 220)   # per room per night, USD
    CAR_DAY = (55, 110)        # per vehicle per day, USD (van/SUV, incl. rough taxes)

    def flight(self, origin, destination, depart, return_, travelers):
        lo, hi = self.FLIGHT_RANGES["medium"]
        # Booking close to departure costs more; widen the top of the range.
        days_out = (depart - date.today()).days
        if days_out < 21:
            hi *= 1.3
        url = (
            "https://www.google.com/travel/flights?q="
            + quote_plus(f"Flights from {origin} to {destination} on {depart} through {return_}")
        )
        return Estimate(
            "flight", lo * travelers, hi * travelers, self.name, "low", url,
            notes=f"{travelers} traveler(s), round trip, per-person ${lo:.0f}-${hi:.0f}. "
                  "Generic range; check Google Flights for real fares.",
            details={"travelers": travelers, "origin": origin, "destination": destination},
        )

    def hotel(self, city, check_in, check_out, rooms):
        nights = max((check_out - check_in).days, 1)
        lo, hi = self.HOTEL_NIGHT
        url = "https://www.hotels.com/Hotel-Search?destination=" + quote_plus(city) + \
              f"&startDate={check_in}&endDate={check_out}&rooms={rooms}"
        return Estimate(
            "hotel", lo * nights * rooms, hi * nights * rooms, self.name, "low", url,
            notes=f"{rooms} room(s) x {nights} night(s), ${lo}-${hi}/night before tax. "
                  "Must be booked via hotels.com.",
            details={"nights": nights, "rooms": rooms, "city": city},
        )

    def car(self, city, pickup, dropoff, vehicles):
        days = max((dropoff - pickup).days, 1)
        lo, hi = self.CAR_DAY
        url = "https://www.enterprise.com/en/car-rental.html"
        return Estimate(
            "car", lo * days * vehicles, hi * days * vehicles, self.name, "low", url,
            notes=f"{vehicles} vehicle(s) x {days} day(s), ${lo}-${hi}/day. "
                  f"Must be booked via enterprise.com (pickup near {city}).",
            details={"days": days, "vehicles": vehicles, "city": city},
        )


class RapidApiEstimator(Estimator):
    """Placeholder for a live provider (e.g. a free-tier RapidAPI travel API).

    Endpoints/response shapes differ per API, so this is intentionally not
    implemented until a specific API is chosen and its docs are read. Until then
    it falls back to the rough estimator so the agent keeps working.
    """

    name = "rapidapi"

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._fallback = RoughEstimator()

    def flight(self, *a, **k):
        return self._fallback.flight(*a, **k)

    def hotel(self, *a, **k):
        return self._fallback.hotel(*a, **k)

    def car(self, *a, **k):
        return self._fallback.car(*a, **k)


def get_estimator() -> Estimator:
    key = os.environ.get("RAPIDAPI_KEY")
    return RapidApiEstimator(key) if key else RoughEstimator()
