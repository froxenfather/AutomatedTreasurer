"""Address suggestions for the tournament venue, from Google's Places API (New).

Needs GOOGLE_MAPS_API_KEY in .env. The key is sent only to Google, from this machine, never to
the web page. One session token covers the keystrokes and the final pick, which is how Google
counts them as a single lookup.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from urllib.parse import quote

HOST = "https://places.googleapis.com/v1"


def available() -> bool:
    return bool(os.environ.get("GOOGLE_MAPS_API_KEY"))


def google(path: str, body: dict | None = None, mask: str | None = None) -> dict:
    """POST `body` if given, otherwise GET. Tests pass their own function with this shape."""
    key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not key:
        raise RuntimeError("Add GOOGLE_MAPS_API_KEY to .env to get address suggestions.")
    headers = {"X-Goog-Api-Key": key, "Content-Type": "application/json"}
    if mask:
        headers["X-Goog-FieldMask"] = mask  # only ask for what is used: Google bills by field
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(HOST + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        try:
            reason = json.load(e)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            reason = f"HTTP {e.code}"
        raise RuntimeError(f"Google Places said: {reason}") from None


def suggest(text: str, token: str, fetch=google) -> list[dict]:
    """Up to five places in the US matching what has been typed."""
    found = fetch("/places:autocomplete",
                  {"input": text, "sessionToken": token, "includedRegionCodes": ["us"]})
    out = []
    for s in found.get("suggestions") or []:
        p = s.get("placePrediction")
        if not p:
            continue
        words = p.get("structuredFormat") or {}
        out.append({
            "id": p["placeId"],
            "name": (words.get("mainText") or p.get("text") or {}).get("text", ""),
            "area": (words.get("secondaryText") or {}).get("text", ""),
        })
    return out[:5]


def address(place_id: str, token: str, fetch=google) -> dict:
    """The chosen place's address, split the way the trip form wants it."""
    found = fetch(f"/places/{quote(place_id, safe='')}?sessionToken={quote(token, safe='')}",
                  mask="addressComponents")
    parts = found.get("addressComponents") or []

    def part(*kinds: str, short: bool = False) -> str:
        for kind in kinds:
            for p in parts:
                if kind in p.get("types", []):
                    return p.get("shortText" if short else "longText", "")
        return ""

    number, road = part("street_number"), part("route", short=True)
    city = part("locality", "postal_town", "sublocality_level_1", "administrative_area_level_3")
    state = part("administrative_area_level_1", short=True)
    return {
        "street": f"{number} {road}".strip() if road else "",
        "city_state": ", ".join(x for x in (city, state) if x),
        "zip": part("postal_code"),
        "has_number": bool(number and road),
    }
