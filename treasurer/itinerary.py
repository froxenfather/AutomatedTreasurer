"""3.6: the itinerary draft, in the form's six sections (data/csc_travel_itinerary_form_guide.md).

Only the conditional fields that apply are shown. A required field with no value is written
as `TODO: verify`, and so is any field listed in trip["unconfirmed"].
"""
from __future__ import annotations

from datetime import date

from .money import money

TODO = "TODO: verify"


def _has(trip: dict, word: str) -> bool:
    """Is a transport type like 'rental' among trip['transport_types']?"""
    return any(word in str(t).lower() for t in trip.get("transport_types") or [])


def build_itinerary(trip: dict, club: dict, today: date | None = None) -> str:
    unconfirmed = set(trip.get("unconfirmed") or [])
    lines: list[str] = []

    def field(label: str, key: str, is_money: bool = False, required: bool = True):
        v = trip.get(key)
        if v is None or v == "" or v == []:
            if required:
                lines.append(f"- **{label}:** {TODO}")
            return
        if isinstance(v, list):
            v = ", ".join(str(x) for x in v)
        elif is_money and isinstance(v, (int, float)):
            v = money(v)
        lines.append(f"- **{label}:** {v}" + (f" ({TODO})" if key in unconfirmed else ""))

    name = f"{club['treasurer_first_name']} {club['treasurer_last_name']}"

    lines.append("## 1. Club Information")
    lines += [f"- **Your Club:** {club['club_name']}",
              f"- **Today's Date:** {(today or date.today()).isoformat()}",
              f"- **Club Contact Name:** {name}",
              f"- **Club Contact CWID:** {club['treasurer_cwid']}",
              f"- **Club Contact Phone Number:** {club['treasurer_phone']}",
              f"- **Your Club Officer Email Address:** {club['officer_email']}"]

    lines.append("\n## 2. Travel Destination")
    field("Destination: Campus/Facility", "destination_facility")
    field("Destination: City, State", "destination_city_state")
    field("Destination: Zip Code", "destination_zip")
    field("Type of Competition", "competition_type")
    field("Departure Date", "departure_date")
    field("Departure Time", "departure_time")
    field("Return Date", "return_date")
    field("Return Time", "return_time")
    field("Excused absences requested", "excused_absences")
    field("Travel Roster (file)", "roster_file")

    lines.append("\n## 3. Funding & Expenses")
    field("Enough funds to cover all expenses?", "funds_answer")
    fee = trip.get("registration_fee_type")
    fee_text = {"online": "Yes, it can be paid online.",
                "cash": "Yes, it will be cash paid on the day of the event.",
                "none": "No", "other": "Other (please explain)"}.get(fee)
    lines.append(f"- **Tournament or registration fees?** {fee_text or TODO}")
    if fee in ("online", "cash"):
        field("Registration fee amount", "registration_fee_amount", is_money=True)
    if fee == "online":
        field("Registration payment link", "registration_fee_url")
    field("Comments", "registration_fee_comments", required=fee == "other")

    lines.append("\n## 4. Lodging Information")
    lodging = trip.get("lodging_type")
    lodging_text = {"hotel": "Hotel",
                    "free_stay": "Staying somewhere we do not need a reservation/payment",
                    "day_trip": "Will not be staying overnight"}.get(lodging)
    lines.append(f"- **Lodging needed:** {lodging_text or TODO}")
    if lodging == "hotel":
        field("Name of Hotel", "hotel_name")
        field("Hotel Address", "hotel_address")
        field("Hotel Phone Number", "hotel_phone")
        field("Hotels.com Link", "hotels_com_link")
        field("Check-In Date", "check_in_date")
        field("Number of Nights Booked", "nights")
        field("Rate Per Night", "rate_per_night", is_money=True)
        field("Type of Room Preferred", "room_type")
        field("Number of Rooms", "rooms")
        field("Names for Hotel Reservation", "reservation_names")
    elif lodging == "free_stay":
        field("Overnight stay details", "overnight_details")

    lines.append("\n## 5. Transportation Information")
    field("Mileage to Destination", "mileage")
    field("How you are getting there", "transport_types")
    field("Comments", "transport_comments", required=_has(trip, "other"))
    if _has(trip, "personal") or _has(trip, "rental"):
        lines.append("\n### Vehicle Travel")
        field("Gas reimbursement", "gas_reimbursement")
        if _has(trip, "rental"):
            field("Rental vehicle type", "rental_vehicle_type")
        field("Number of Vehicles", "vehicles")
        field("Drivers", "drivers", required=False)
    if _has(trip, "air"):
        lines.append("\n### Airline Travel")
        field("Preferred Airline", "airline")
        field("Rate per Ticket", "ticket_rate", is_money=True)
        field("Flight Number - Departing", "departing_flight")
        field("Flight Number - Returning", "returning_flight")

    lines.append("\n## 6. Emergency Action Plan & Travel Acknowledgement")
    for ack in ("Travel Approval", "Policy Adherence & Accuracy",
                "Accident/Injury Reporting", "Itinerary Changes"):
        lines.append(f"- **{ack}:** {name}")

    return "# Travel Itinerary (DRAFT)\n\n" + "\n".join(lines) + "\n"
