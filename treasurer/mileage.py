"""3.4 Mileage: driving distance from campus to the destination (form section 5).

Free, no API key: OpenStreetMap Nominatim (address -> coordinates) and the public OSRM
demo server (driving routes). Both are fair-use services, fine for a class project.
"""
from __future__ import annotations

from urllib.parse import quote, quote_plus

from . import research
from .research import ResearchResult

NOMINATIM = "https://nominatim.openstreetmap.org/search?format=json&limit=1&q="
OSRM = "https://router.project-osrm.org/route/v1/driving/{a};{b}?overview=false&alternatives=true"
METERS_PER_MILE = 1609.344


def geocode(place: str, fetch=None) -> tuple[float, float]:
    """(lon, lat) of a place; raises ValueError if it can't be found."""
    hits = (fetch or research.fetch_json)(NOMINATIM + quote_plus(place))
    if not hits:
        raise ValueError(f"Could not find a location for {place!r}. Try a city and zip code.")
    return float(hits[0]["lon"]), float(hits[0]["lat"])


def research_mileage(origin: str, destination: str, fetch=None) -> dict:
    """Driving options from `origin` to `destination`, shortest first, with a recommendation."""
    fetch = fetch or research.fetch_json
    (a_lon, a_lat), (b_lon, b_lat) = geocode(origin, fetch), geocode(destination, fetch)
    data = fetch(OSRM.format(a=f"{a_lon},{a_lat}", b=f"{b_lon},{b_lat}"))
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError(f"No driving route from {origin!r} to {destination!r}.")
    options = [{"one_way_miles": round(r["distance"] / METERS_PER_MILE, 1),
                "round_trip_miles": round(2 * r["distance"] / METERS_PER_MILE, 1),
                "drive_hours_one_way": round(r["duration"] / 3600, 1)}
               for r in data["routes"]]
    options.sort(key=lambda o: o["one_way_miles"])
    best = options[0]
    why = (f"Shortest driving route: {best['one_way_miles']} miles one way "
           f"({best['round_trip_miles']} round trip, about {best['drive_hours_one_way']} h each way).")
    verify = f"https://www.google.com/maps/dir/{quote(origin)}/{quote(destination)}"
    return ResearchResult("mileage", options, best, why, "OpenStreetMap Nominatim + OSRM", verify,
                          notes="The form's 'Mileage to Destination' is not specified as one-way or "
                                "round trip; one-way is the usual reading. Confirm with the treasurer."
                          ).to_dict()
