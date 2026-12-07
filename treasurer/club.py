"""Fixed club values for the itinerary form (sections 1 and 6).

data/club_config.json holds FAKE values and is in git. Put the real values in
data/club_config.local.json (same keys); git ignores it, and it is used when present.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = Path("data") / "club_config.json"
LOCAL = Path("data") / "club_config.local.json"

KEYS = ["club_name", "treasurer_first_name", "treasurer_last_name", "treasurer_cwid",
        "treasurer_phone", "officer_email", "home_city", "home_airport"]


def load_club_config(path: str | None = None) -> dict:
    p = Path(path) if path else (LOCAL if LOCAL.exists() else DEFAULT)
    config = json.loads(p.read_text())
    missing = [k for k in KEYS if not config.get(k)]
    if missing:
        raise ValueError(f"{p} is missing: {', '.join(missing)}")
    return config
