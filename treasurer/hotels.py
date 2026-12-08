"""3.4 Hotels via Booking.com by DataCrawler on RapidAPI.

Search the city, take the cheapest well-reviewed hotels, then fetch details for a few of them
(address, zip, room type, breakfast). The API gives no phone number, and the treasurer must
look up the hotels.com listing by hand, so both are left for them (see `notes`).
"""
from __future__ import annotations

from datetime import date
from urllib.parse import quote_plus

from . import research
from .research import BOOKING_HOST, ResearchResult

MIN_REVIEW = 7.0     # ignore poorly reviewed hotels
DETAIL_COUNT = 3     # hotels we pay a details call for (keeps free-tier use low)
RADII_KM = (10, 40)  # search close to the venue first; widen only if that finds too few
ENOUGH, PAGE = 5, 20


def find_hotels(city: str, check_in: date, check_out: date, rooms: int, adults: int,
                fetch=None) -> list[dict]:
    """Every well-reviewed search result for the city, cheapest first (two API calls)."""
    fetch = fetch or research.rapid_get
    dest = fetch(BOOKING_HOST, "/api/v1/hotels/searchDestination", query=city).get("data") or []
    if not dest:
        raise ValueError(f"No hotel destination found for {city!r}.")
    found = fetch(BOOKING_HOST, "/api/v1/hotels/searchHotels", dest_id=dest[0]["dest_id"],
                  search_type=dest[0]["search_type"].upper(), arrival_date=check_in.isoformat(),
                  departure_date=check_out.isoformat(), adults=adults, room_qty=rooms,
                  currency_code="USD")
    hotels = [h for h in (found.get("data") or {}).get("hotels", [])
              if h["property"].get("reviewScore", 0) >= MIN_REVIEW]
    hotels.sort(key=lambda h: h["property"]["priceBreakdown"]["grossPrice"]["value"])
    return hotels


def find_hotels_near(point: tuple[float, float], check_in: date, check_out: date, rooms: int,
                     adults: int, fetch=None) -> list[dict]:
    """Well-reviewed hotels around (lat, lon), cheapest first, shaped like `find_hotels` results.

    Searching by city name is not enough for a big city: "Phoenix, AZ" means Downtown to the
    API, which can be 20 miles from the venue. Uses up to two pages (about 40 hotels)."""
    fetch = fetch or research.rapid_get

    def page(radius: int, number: int) -> list[dict]:
        res = fetch(BOOKING_HOST, "/api/v1/hotels/searchHotelsByCoordinates",
                    latitude=round(point[0], 5), longitude=round(point[1], 5), radius=radius,
                    page_number=number, arrival_date=check_in.isoformat(),
                    departure_date=check_out.isoformat(), adults=adults, room_qty=rooms,
                    currency_code="USD")
        return (res.get("data") or {}).get("result") or []

    found: dict = {}
    for radius in RADII_KM:
        raw = page(radius, 1)
        if len(raw) >= PAGE:
            raw += page(radius, 2)
        for r in raw:
            price = ((r.get("composite_price_breakdown") or {}).get("gross_amount") or {}).get("value")
            if price and not r.get("soldout") and (r.get("review_score") or 0) >= MIN_REVIEW:
                found[r["hotel_id"]] = {"hotel_id": r["hotel_id"], "property": {
                    "name": r["hotel_name"], "latitude": r["latitude"], "longitude": r["longitude"],
                    "reviewScore": r["review_score"], "priceBreakdown": {"grossPrice": {"value": price}}}}
        if len(found) >= ENOUGH:
            break
    return sorted(found.values(), key=lambda h: h["property"]["priceBreakdown"]["grossPrice"]["value"])


def hotel_option(h: dict, check_in: date, check_out: date, rooms: int, adults: int,
                 fetch=None) -> dict:
    """One search result plus its details (one API call)."""
    fetch = fetch or research.rapid_get
    nights = max((check_out - check_in).days, 1)
    p, total = h["property"], h["property"]["priceBreakdown"]["grossPrice"]["value"]
    d = (fetch(BOOKING_HOST, "/api/v1/hotels/getHotelDetails", hotel_id=h["hotel_id"],
               arrival_date=check_in.isoformat(), departure_date=check_out.isoformat(),
               adults=adults, room_qty=rooms, currency_code="USD").get("data") or {})
    blocks = d.get("block") or [{}]
    breakfast = d.get("hotel_include_breakfast")
    return {
        "name": p["name"],
        "address": ", ".join(x for x in (d.get("address"), d.get("city_trans"), d.get("zip")) if x),
        "phone": None,  # not provided by this API
        "rate_per_night": round(total / nights / rooms, 2),   # per room, taxes included
        "total": round(total, 2),
        "nights": nights, "rooms": rooms,
        "room_type": blocks[0].get("room_name"),
        "breakfast_included": None if breakfast is None else bool(breakfast),
        "review_score": p.get("reviewScore"),
        "booking_url": d.get("url"),
    }


def research_hotels(city: str, check_in: date, check_out: date, rooms: int, adults: int,
                    prefer_breakfast: bool = True, fetch=None) -> dict:
    fetch = fetch or research.rapid_get
    found = find_hotels(city, check_in, check_out, rooms, adults, fetch)
    options = [hotel_option(h, check_in, check_out, rooms, adults, fetch)
               for h in found[:DETAIL_COUNT]]

    verify = ("https://www.hotels.com/Hotel-Search?destination=" + quote_plus(city)
              + f"&startDate={check_in}&endDate={check_out}&rooms={rooms}")
    if not options:
        return ResearchResult("hotel", [], None, f"No hotels with a review score of {MIN_REVIEW}+ found.",
                              "Booking.com (RapidAPI)", verify).to_dict()

    pool = options
    if prefer_breakfast and any(o["breakfast_included"] for o in options):
        pool = [o for o in options if o["breakfast_included"]]
    best = min(pool, key=lambda o: o["rate_per_night"])
    why = f"Cheapest at ${best['rate_per_night']:.2f}/room/night (taxes included)"
    if prefer_breakfast and best["breakfast_included"]:
        why += ", and it includes breakfast."
    elif prefer_breakfast and not any(o["breakfast_included"] for o in options):
        why += ". Breakfast is not included at any of these (or the API did not say); check hotels.com."
    else:
        why += "."
    return ResearchResult(
        "hotel", options, best, why, "Booking.com (RapidAPI)", verify,
        notes="Prices are estimates for these dates. The API gives no phone number: find the "
              "phone and the hotels.com link on hotels.com from the name and address."
    ).to_dict()
