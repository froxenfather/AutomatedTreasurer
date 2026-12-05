import json

from treasurer import tools
from treasurer.intake import check_trip_details

FULL = {
    "destination_facility": "CU Boulder Rec Center",
    "destination_city_state": "Boulder, CO",
    "destination_zip": "80309",
    "competition_type": "Tournament",
    "departure_date": "2027-03-20",
    "departure_time": "08:00 AM",
    "return_date": "2027-03-21",
    "return_time": "06:00 PM",
    "excused_absences": "No",
    "going": ["Aj Aaron", "Ben Barns"],
    "registration_fee_type": "none",
    "lodging_type": "day_trip",
    "transport_types": ["Personal Vehicles"],
}


def without(*keys):
    return {k: v for k, v in FULL.items() if k not in keys}


def test_full_request_is_complete():
    out = check_trip_details(FULL)
    assert out["complete"] is True
    assert out["questions"] == []


def test_missing_dates_and_zip_asks_exactly_those():
    out = check_trip_details(without("departure_date", "return_date", "destination_zip"))
    assert out["missing"] == ["destination_zip", "departure_date", "return_date"]
    assert len(out["questions"]) == 3


def test_online_fee_needs_amount_and_link():
    out = check_trip_details({**FULL, "registration_fee_type": "online"})
    assert out["missing"] == ["registration_fee_amount", "registration_fee_url"]


def test_cash_fee_needs_amount_only():
    out = check_trip_details({**FULL, "registration_fee_type": "cash", "registration_fee_amount": 300})
    assert out["complete"] is True


def test_unknown_choice_is_asked_again():
    out = check_trip_details({**FULL, "lodging_type": "tent"})
    assert out["missing"] == ["lodging_type"]


def test_guessed_field_must_be_confirmed():
    out = check_trip_details(FULL, guessed=["destination_zip"])
    assert out["complete"] is False
    assert out["confirm"] == ["I filled in destination_zip as '80309'. Is that right?"]


def test_empty_list_counts_as_missing():
    assert check_trip_details({**FULL, "going": []})["missing"] == ["going"]


def test_tool_returns_questions():
    out = json.loads(tools.run_tool("check_trip_details", {"details": without("destination_zip")}))
    assert out["missing"] == ["destination_zip"]
