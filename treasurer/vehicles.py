"""3.4 Rental vehicles via Booking.com Car Rental (v2) by DataCrawler on RapidAPI.

Results are mapped onto the form's five vehicle types (Compact / Full Size / Minivan / Large SUV /
12-Passenger Van). For each type we keep the cheapest listing, work out how many vehicles the
headcount needs, and recommend the type with the lowest total.
"""
from __future__ import annotations

import math
import re
from datetime import date

from . import research
from .research import BOOKING_HOST, ResearchResult

# Each extra vehicle needs another driver and more parking and coordination. When picking the
# recommended option, every vehicle is treated as costing this much more, so a van that is
# slightly pricier than two cars still wins.
VEHICLE_PENALTY = 50.0

TYPES = ["Compact", "Full Size", "Minivan", "Large SUV", "12-Passenger Van"]


def classify(subtitle: str, seats: int) -> str | None:
    """Form vehicle type for a listing, or None (5-seat SUVs, premium cars, ... are skipped)."""
    s = (subtitle or "").lower()
    if "minivan" in s:
        return "12-Passenger Van" if seats >= 12 else "Minivan"
    if "suv" in s:
        return "Large SUV" if seats >= 7 else None
    if "small car" in s:
        return "Compact"
    if "medium car" in s or "large car" in s:
        return "Full Size"
    return None


def _price(text: str) -> float | None:
    m = re.search(r"[\d,]+(?:\.\d+)?", text or "")
    return float(m.group().replace(",", "")) if m else None


def search_listings(place: str, pickup: date, dropoff: date, travelers: int,
                    pickup_time: str = "10:00", dropoff_time: str = "10:00",
                    driver_age: int = 30, fetch=None,
                    near: tuple[float, float] | None = None) -> list[dict]:
    """Every listing that maps to a form vehicle type, with the vehicles the group needs.

    `near` is where the place really is, e.g. an airport's position. Matches elsewhere are
    ignored, and if none is close the search is made around `near` itself."""
    fetch = fetch or research.rapid_get
    dest = fetch(BOOKING_HOST, "/api/v2/cars/searchDestination", term=place).get("data") or []
    points = [(d["coordinates"]["latitude"], d["coordinates"]["longitude"]) for d in dest]
    if near:
        lat, lon = next((p for p in points
                         if abs(p[0] - near[0]) < 0.1 and abs(p[1] - near[1]) < 0.1), near)
    elif points:
        lat, lon = points[0]
    else:
        raise ValueError(f"No rental location found for {place!r}.")
    res = fetch(BOOKING_HOST, "/api/v2/cars/searchCarRentals", pick_up_latitude=lat, pick_up_longitude=lon,
                drop_off_latitude=lat, drop_off_longitude=lon, pick_up_date=pickup.isoformat(),
                drop_off_date=dropoff.isoformat(), pick_up_time=pickup_time, drop_off_time=dropoff_time,
                driver_age=driver_age, currency_code="USD")
    items = ((res.get("data") or {}).get("content") or {}).get("items") or []

    listings: list[dict] = []
    for it in items:
        if it.get("type") != "CAR_CARD":
            continue
        c = it["content"]
        seats_m = re.match(r"\s*(\d+)\s*seats?", c.get("specs") or "")
        seats, price = int(seats_m.group(1)) if seats_m else 0, _price(c["pricing"]["finalPriceDisplay"])
        kind = classify(c.get("subtitle"), seats)
        if not kind or not seats or price is None:
            continue
        vehicles = math.ceil(travelers / seats)
        where = c.get("location", {}).get("pickup") or {}
        listings.append({
            "vehicle_type": kind, "example": f"{c['title'].strip()} {c.get('subtitle', '')}".strip(),
            "supplier": c["supplier"]["name"], "seats": seats,
            "price_per_vehicle": price, "vehicles_needed": vehicles,
            "total": round(price * vehicles, 2), "days": max((dropoff - pickup).days, 1),
            "pickup_location": where.get("location"),
            "pickup_detail": where.get("detail"),   # "In Terminal", "Shuttle Bus", "Downtown"
            "free_cancellation": any("cancellation" in b.get("text", "").lower() for b in c.get("badges", [])),
        })
    return listings


def research_vehicles(place: str, pickup: date, dropoff: date, travelers: int,
                      pickup_time: str = "10:00", dropoff_time: str = "10:00",
                      drivers: list[str] | None = None, vehicle_penalty: float = VEHICLE_PENALTY,
                      fetch=None) -> dict:
    """`drivers` = Approved Drivers who are going, coaches included (see roster.drivers_on_trip).
    When given, each option is checked against it and options without enough drivers are not
    recommended. None skips the check."""
    cheapest: dict[str, dict] = {}
    for o in search_listings(place, pickup, dropoff, travelers, pickup_time, dropoff_time, fetch=fetch):
        kind = o["vehicle_type"]
        if kind not in cheapest or o["price_per_vehicle"] < cheapest[kind]["price_per_vehicle"]:
            cheapest[kind] = o
    options = sorted(cheapest.values(), key=lambda o: o["total"])
    for o in options:
        o["drivers_available"] = None if drivers is None else len(drivers)
        o["enough_drivers"] = None if drivers is None else o["vehicles_needed"] <= len(drivers)
    verify = "https://www.enterprise.com/en/car-rental.html"
    if not options:
        return ResearchResult("vehicle", [], None, "No matching rental vehicles found.",
                              "Booking.com Car Rental (RapidAPI)", verify).to_dict()
    viable = [o for o in options if o["enough_drivers"] is not False]
    if viable:
        # Fewer vehicles preferred: each one adds `vehicle_penalty` to its price when ranking.
        best = min(viable, key=lambda o: (o["total"] + vehicle_penalty * o["vehicles_needed"], o["vehicles_needed"]))
        why = (f"Recommended for {travelers} people: {best['vehicles_needed']} x {best['vehicle_type']} "
               f"at ${best['price_per_vehicle']:,.2f} each for {best['days']} day(s), "
               f"${best['total']:,.2f} total. Fewer vehicles are preferred (each counts as "
               f"${vehicle_penalty:,.0f} extra when ranking)")
        cheapest_total = min(o["total"] for o in viable)
        why += (f"; this is ${best['total'] - cheapest_total:,.2f} more than the cheapest option."
                if best["total"] > cheapest_total else "; it is also the cheapest option.")
        if drivers is not None:
            why += (f" {len(drivers)} approved driver(s) are going for "
                    f"{best['vehicles_needed']} vehicle(s).")
    else:
        best = min(options, key=lambda o: (o["vehicles_needed"], o["total"]))
        why = (f"NOT ENOUGH DRIVERS: only {len(drivers)} approved driver(s) are going, but "
               f"even the fewest vehicles ({best['vehicles_needed']} x {best['vehicle_type']}) needs "
               f"{best['vehicles_needed']}. Add approved drivers, fly, or change the group.")
    return ResearchResult(
        "vehicle", options, best, why, "Booking.com Car Rental (RapidAPI)", verify,
        notes="Prices are per vehicle for the whole rental and come from a booking aggregator; "
              "Mines requires booking through enterprise.com, so verify the price there. "
              "Vehicle count assumes every seat is used."
    ).to_dict()
