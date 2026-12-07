"""Travel info is due 14 days before departure."""
from __future__ import annotations

from datetime import date, timedelta

NOTICE_DAYS = 14


def check_deadline(departure: date, today: date | None = None) -> dict:
    """Submission deadline for a trip, and whether it is already too late.

    Submitting on the deadline day itself (exactly 14 days out) is still on time.
    """
    today = today or date.today()
    deadline = departure - timedelta(days=NOTICE_DAYS)
    return {
        "departure": departure.isoformat(),
        "submission_deadline": deadline.isoformat(),
        "days_until_departure": (departure - today).days,
        "too_late": today > deadline,
    }
