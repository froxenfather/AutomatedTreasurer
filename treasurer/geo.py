"""Nearest airports and driving miles, for ranking options by how convenient they are.

data/airports_us.csv is the US large/medium airports with scheduled service, filtered from
OurAirports (public domain, https://ourairports.com/data/). Driving distances come from the
public OSRM server and addresses from Nominatim, both free fair-use services.
Points are (latitude, longitude).
"""
from __future__ import annotations

import csv
import math
import time
from pathlib import Path

from . import research
from .mileage import METERS_PER_MILE, geocode

AIRPORTS_CSV = Path(__file__).resolve().parent.parent / "data" / "airports_us.csv"
OSRM_TABLE = ("https://router.project-osrm.org/table/v1/driving/{coords}"
              "?sources=0&annotations=distance,duration")
ROAD_FACTOR, ROUGH_MPH = 1.3, 40  # only used when routing is unavailable
NOMINATIM_SECONDS = 1.1           # Nominatim allows one request per second
_last_lookup = 0.0
_found: dict[str, tuple[float, float]] = {}


def load_airports(path: Path = AIRPORTS_CSV) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [{**r, "lat": float(r["lat"]), "lon": float(r["lon"])} for r in csv.DictReader(f)]


def straight_miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def nearby_airports(point: tuple[float, float], max_miles: float = 100,
                    airports: list[dict] | None = None) -> list[dict]:
    """Up to two airports worth searching: the closest, plus the closest major one (or the
    next closest). If nothing is within `max_miles`, just the nearest one."""
    ranked = sorted(({**a, "straight_miles": straight_miles(point, (a["lat"], a["lon"]))}
                     for a in (airports or load_airports())), key=lambda a: a["straight_miles"])
    near = [a for a in ranked if a["straight_miles"] <= max_miles] or ranked[:1]
    picks = near[:1]
    rest = near[1:]
    second = next((a for a in rest if a["size"] == "large"), rest[0] if rest else None)
    return picks + ([second] if second else [])


def locate(*queries: str, fetch=None) -> tuple[float, float]:
    """(lat, lon) of the first query that can be found."""
    global _last_lookup
    for q in (q for q in queries if q and q.strip(" ,")):
        if fetch is None and q in _found:
            return _found[q]
        if fetch is None:
            time.sleep(max(0.0, _last_lookup + NOMINATIM_SECONDS - time.monotonic()))
            _last_lookup = time.monotonic()
        try:
            lon, lat = geocode(q, fetch)
        except ValueError:
            continue
        if fetch is None:
            _found[q] = (lat, lon)
        return lat, lon
    raise ValueError(f"Could not find a location for {queries[0]!r}. Check the address.")


def drive(origin: tuple[float, float], points: list[tuple[float, float]], fetch=None) -> list[dict]:
    """Driving {miles, hours, approx} from `origin` to each of `points`, in one request."""
    if not points:
        return []
    coords = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in [origin, *points])
    try:
        data = (fetch or research.fetch_json)(OSRM_TABLE.format(coords=coords))
        meters, seconds = data["distances"][0][1:], data["durations"][0][1:]
    except Exception:  # routing is a nicety: fall back to a rough straight-line figure
        meters = seconds = [None] * len(points)
    out = []
    for p, m, s in zip(points, meters, seconds):
        if m is None or s is None:
            miles = straight_miles(origin, p) * ROAD_FACTOR
            out.append({"miles": round(miles, 1), "hours": miles / ROUGH_MPH, "approx": True})
        else:
            out.append({"miles": round(m / METERS_PER_MILE, 1), "hours": s / 3600, "approx": False})
    return out
