"""3.7: treasurer review gate. An itinerary is final only after an explicit "approve".

State lives in a small JSON file next to the itinerary. Approval is tied to a hash of the
exact text that was shown, so any edit after approval puts the itinerary back to a draft.
"""
from __future__ import annotations

import hashlib
import json
import os
import re

DRAFT, PENDING, CHANGES, APPROVED = "draft", "pending_review", "changes_requested", "approved"

# Which step to redo for a requested change, by itinerary section number.
STEP_FOR_SECTION = {
    1: "club config (data/club_config.json)",
    2: "check_trip_details, then build_roster (3.1/3.2)",
    3: "trip_cost (3.5)",
    4: "estimate_hotel / lodging details (3.4)",
    5: "estimate_flights / estimate_rental_car / mileage (3.4)",
    6: "build_itinerary",
}


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _save(path: str, state: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)


def is_approval(reply: str) -> bool:
    """True only if the treasurer's whole reply is the word 'approve' (or 'approved')."""
    return re.fullmatch(r"\s*approved?\s*[.!]?\s*", reply or "", re.IGNORECASE) is not None


def status(path: str, itinerary_text: str) -> str:
    st = _load(path)
    if st.get("hash") != _hash(itinerary_text):
        return DRAFT  # new or edited text: whatever was decided before no longer applies
    return st.get("status", DRAFT)


def request_review(path: str, itinerary_text: str) -> dict:
    _save(path, {"hash": _hash(itinerary_text), "status": PENDING})
    return {"status": PENDING, "final": False,
            "next": "Show the itinerary to the treasurer and wait for their reply. "
                    "It is not final until they say 'approve'."}


def approve(path: str, itinerary_text: str, treasurer_reply: str) -> dict:
    if status(path, itinerary_text) != PENDING:
        return {"status": status(path, itinerary_text), "final": False,
                "error": "This itinerary text has not been shown for review. Call request_review first."}
    if not is_approval(treasurer_reply):
        return {"status": PENDING, "final": False,
                "error": "Not approved: the treasurer's reply must be exactly 'approve'. "
                         "If they asked for changes, call request_changes."}
    _save(path, {"hash": _hash(itinerary_text), "status": APPROVED})
    return {"status": APPROVED, "final": True}


def request_changes(path: str, itinerary_text: str, section: int, note: str) -> dict:
    _save(path, {"hash": _hash(itinerary_text), "status": CHANGES, "section": section, "note": note})
    return {"status": CHANGES, "final": False, "redo": STEP_FOR_SECTION.get(section, STEP_FOR_SECTION[6]),
            "next": "Redo that step, rebuild the itinerary, then call request_review again."}


def require_final(path: str, itinerary_text: str) -> None:
    """Call before anything is submitted (3.8). Raises unless the exact text is approved."""
    if status(path, itinerary_text) != APPROVED:
        raise PermissionError("Itinerary is not approved; refusing to treat it as final.")
