"""3.4: shared shape for the live travel research tools (hotels, vehicles, flights, mileage).

Every tool returns a few options plus its own recommendation and why. The treasurer must
verify prices on the real site, so a result carries a `verify_url` where one applies.
"""
from __future__ import annotations

import json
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
