"""3.1: compare what the treasurer gave against the form's required fields.

Returns a question for every required field that is missing, and a confirm question for
every field the agent filled in itself (listed in `guessed`). Hotel, vehicle and flight
details are left out: the research tools (3.4) find those.
"""
from __future__ import annotations

# field -> question to ask when it's missing
REQUIRED = {
    "destination_facility": "Which campus or facility is the competition at?",
    "destination_city_state": "What city and state is it in?",
    "destination_zip": "What is the destination zip code?",
    "competition_type": "What type of competition is it?",
    "departure_date": "What date do you leave?",
    "departure_time": "What time do you leave (HH:MM AM/PM)?",
    "return_date": "What date do you come back?",
    "return_time": "What time do you get back (HH:MM AM/PM)?",
    "excused_absences": "Are you requesting excused absences for this trip (yes/no)?",
    "going": "Who is going (first and last names)?",
    "registration_fee_type": "Is there a registration fee: online, cash on the day, none, or other?",
    "lodging_type": "Lodging: hotel, staying somewhere free, or not staying overnight?",
    "transport_types": "How are you getting there: personal vehicles, rental vehicles, airfare, or other?",
}

# extra fields that are only required for some answers
CONDITIONAL = {
    ("registration_fee_type", "online"): {
        "registration_fee_amount": "How much is the registration fee?",
        "registration_fee_url": "What is the link to the registration payment page?",
    },
    ("registration_fee_type", "cash"): {
        "registration_fee_amount": "How much is the registration fee?",
    },
    ("lodging_type", "free_stay"): {
        "overnight_details": "Where are you staying: address, who lives there, and how you know them?",
    },
}

CHOICES = {
    "registration_fee_type": {"online", "cash", "none", "other"},
    "lodging_type": {"hotel", "free_stay", "day_trip"},
}


def _blank(v) -> bool:
    return v is None or (isinstance(v, (str, list)) and not v)


def check_trip_details(details: dict, guessed: list[str] | None = None) -> dict:
    needed = dict(REQUIRED)
    for (field, answer), extra in CONDITIONAL.items():
        if details.get(field) == answer:
            needed.update(extra)

    missing = []
    for field in needed:
        v = details.get(field)
        if _blank(v) or (field in CHOICES and v not in CHOICES[field]):
            missing.append(field)

    to_confirm = [f for f in (guessed or []) if f in needed and f not in missing]
    return {
        "complete": not missing and not to_confirm,
        "missing": missing,
        "questions": [needed[f] for f in missing],
        "confirm": [f"I filled in {f} as {details[f]!r}. Is that right?" for f in to_confirm],
    }
