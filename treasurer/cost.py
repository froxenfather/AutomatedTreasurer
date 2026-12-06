"""3.5: total a trip and answer the form's "enough funds?" question with can_afford."""
from __future__ import annotations

from . import budget

# The two answers on the itinerary form (section 3), word for word.
FUNDS_YES = "Yes, I confirm we currently and will have enough funds to cover the expenses."
FUNDS_NO = "No, I understand this will not be approved until we do."


def trip_cost(path: str, semester: str | None = None, tournament: str | None = None,
              registration: float = 0, lodging: float = 0, transport: float = 0,
              flights: float = 0, reserve: float = 0.0) -> dict:
    parts = {"registration": registration, "lodging": lodging,
             "transport": transport, "flights": flights}
    total = round(sum(parts.values()), 2)
    check = budget.can_afford(path, total, reserve, semester, tournament)
    return {
        **parts,
        "total": total,
        "affordable": check["affordable"],
        "funds_answer": FUNDS_YES if check["affordable"] else FUNDS_NO,
        "remaining_after": check["remaining_after"],
        "semester": check["semester"],
    }
