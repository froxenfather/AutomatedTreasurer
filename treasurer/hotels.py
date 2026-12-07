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


def research_hotels(city: str, check_in: date, check_out: date, rooms: int, adults: int,
                    prefer_breakfast: bool = True, fetch=None) -> dict:
    fetch = fetch or research.rapid_get
    nights = max((check_out - check_in).days, 1)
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

    options = []
    for h in hotels[:DETAIL_COUNT]:
        p, total = h["property"], h["property"]["priceBreakdown"]["grossPrice"]["value"]
        d = (fetch(BOOKING_HOST, "/api/v1/hotels/getHotelDetails", hotel_id=h["hotel_id"],
                   arrival_date=check_in.isoformat(), departure_date=check_out.isoformat(),
                   adults=adults, room_qty=rooms, currency_code="USD").get("data") or {})
        blocks = d.get("block") or [{}]
        breakfast = d.get("hotel_include_breakfast")
        options.append({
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
        })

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
