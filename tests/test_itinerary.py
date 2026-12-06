import json
from datetime import date

from treasurer import tools
from treasurer.itinerary import TODO, build_itinerary

CLUB = {"club_name": "Example Club", "treasurer_first_name": "Pat", "treasurer_last_name": "Example",
        "treasurer_cwid": "99999999", "treasurer_phone": "303-555-0100",
        "officer_email": "example_club@mines.edu", "home_city": "Golden, CO", "home_airport": "DEN"}

# A complete day trip by personal vehicles, no registration fee.
DAY_TRIP = {
    "destination_facility": "CU Boulder Rec Center", "destination_city_state": "Boulder, CO",
    "destination_zip": "80309", "competition_type": "Tournament",
    "departure_date": "2027-03-20", "departure_time": "08:00 AM",
    "return_date": "2027-03-20", "return_time": "06:00 PM", "excused_absences": "No",
    "roster_file": "output/travel_roster.txt", "funds_answer": "Yes, I confirm ...",
    "registration_fee_type": "none", "lodging_type": "day_trip", "mileage": 25,
    "transport_types": ["Personal Vehicles"], "gas_reimbursement": "No, I don't want reimbursement.",
    "vehicles": 2,
}


def doc(trip):
    return build_itinerary(trip, CLUB, date(2027, 3, 1))


def test_complete_trip_has_no_todo_and_all_six_sections():
    text = doc(DAY_TRIP)
    assert TODO not in text
    for n in range(1, 7):
        assert f"## {n}." in text


def test_missing_required_field_is_todo():
    text = doc({k: v for k, v in DAY_TRIP.items() if k != "destination_zip"})
    assert f"**Destination: Zip Code:** {TODO}" in text


def test_unconfirmed_field_is_todo():
    text = doc({**DAY_TRIP, "unconfirmed": ["destination_zip"]})
    assert f"**Destination: Zip Code:** 80309 ({TODO})" in text


def test_no_airline_or_hotel_section_when_not_needed():
    text = doc(DAY_TRIP)
    assert "Airline Travel" not in text
    assert "Name of Hotel" not in text
    assert "Rental vehicle type" not in text


def test_airline_section_only_when_flying():
    text = doc({**DAY_TRIP, "transport_types": ["Airfare"], "airline": "United", "ticket_rate": 250})
    assert "Airline Travel" in text
    assert "**Rate per Ticket:** $250.00" in text
    assert "Vehicle Travel" not in text
    assert f"**Flight Number - Departing:** {TODO}" in text


def test_hotel_fields_only_for_hotel():
    text = doc({**DAY_TRIP, "lodging_type": "hotel", "hotel_name": "Test Inn"})
    assert "**Name of Hotel:** Test Inn" in text
    assert f"**Hotels.com Link:** {TODO}" in text
    assert "Overnight stay details" not in text


def test_online_fee_shows_amount_and_link():
    text = doc({**DAY_TRIP, "registration_fee_type": "online", "registration_fee_amount": 300})
    assert "**Registration fee amount:** $300.00" in text
    assert f"**Registration payment link:** {TODO}" in text
    assert "Registration fee amount" not in doc(DAY_TRIP)


def test_rental_type_only_for_rentals():
    text = doc({**DAY_TRIP, "transport_types": ["Rental Vehicles"], "rental_vehicle_type": "Minivan"})
    assert "**Rental vehicle type:** Minivan" in text


def test_acknowledgements_use_treasurer_full_name():
    assert doc(DAY_TRIP).count(":** Pat Example") == 5  # contact name + 4 acknowledgements


def test_tool_writes_file(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "ITINERARY_PATH", str(tmp_path / "itinerary.md"))
    out = json.loads(tools.run_tool("build_itinerary", {"trip": DAY_TRIP}))
    assert (tmp_path / "itinerary.md").read_text(encoding="utf-8") == out["itinerary"]
    assert "## 6." in out["itinerary"]
