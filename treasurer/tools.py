"""Tool schemas the Claude agent can call, plus the dispatcher that runs them."""
from __future__ import annotations

import json
import os
from datetime import date

from . import budget
from .cost import trip_cost
from .deadline import check_deadline
from .estimators import get_estimator
from .club import load_club_config
from .intake import REQUIRED, check_trip_details
from .itinerary import build_itinerary
from .flights import research_flights
from .hotels import research_hotels
from .mileage import research_mileage
from .vehicles import research_vehicles
from .money import format_money
from . import review
from .roster import build_roster, drivers_on_trip, pick_drivers, write_roster

BUDGET_PATH = os.environ.get("BUDGET_PATH", os.path.join("data", "budget_v2.xlsx"))
RESERVE = float(os.environ.get("BUDGET_RESERVE", "0"))
# Has real CWIDs, so it goes in output/, which git ignores.
ROSTER_PATH = os.environ.get("ROSTER_PATH", os.path.join("output", "travel_roster.txt"))
ITINERARY_PATH = os.environ.get("ITINERARY_PATH", os.path.join("output", "itinerary.md"))
REVIEW_PATH = os.environ.get("REVIEW_PATH", os.path.join("output", "review.json"))

SEMESTER_DESC = ("Semester the money is spent in, e.g. 'Fall 2026' or 'Spring 2027' "
                 "(Jan-May = Spring, otherwise Fall). Omit to use the current semester.")

TOOLS = [
    {
        "name": "budget_summary",
        "description": "Estimated vs actual revenue, expenses and ending balance for every semester, "
                       "plus the trips planned in the chosen semester. Proposed trips are not counted.",
        "input_schema": {
            "type": "object",
            "properties": {
                "semester": {"type": "string", "description": SEMESTER_DESC},
            },
        },
    },
    {
        "name": "can_afford",
        "description": "Check whether the club can afford a trip or purchase of a given total cost (USD). "
                       "Affordable means every ESTIMATED semester ending balance, from this semester on, "
                       "stays >= the reserve after adding the cost. If `tournament` names a trip already "
                       "in the plan, the cost REPLACES its current estimate instead of adding to it.",
        "input_schema": {
            "type": "object",
            "properties": {
                "cost": {"type": "number", "description": "Total cost in USD"},
                "semester": {"type": "string", "description": SEMESTER_DESC},
                "tournament": {"type": "string",
                               "description": "Tournament name, only if this cost is for a trip "
                                              "(e.g. 'New Years Fest'). Omit for purchases."},
            },
            "required": ["cost"],
        },
    },
    {
        "name": "trip_cost",
        "description": "Total a trip (registration + lodging + transport + flights, USD) and answer the "
                       "form's 'enough funds?' question using can_afford. Returns the exact form answer.",
        "input_schema": {
            "type": "object",
            "properties": {
                "registration": {"type": "number"},
                "lodging": {"type": "number"},
                "transport": {"type": "number", "description": "Rental cars or gas"},
                "flights": {"type": "number"},
                "semester": {"type": "string", "description": SEMESTER_DESC},
                "tournament": {"type": "string", "description": "Tournament name, so an existing estimate is replaced"},
            },
        },
    },
    {
        "name": "check_deadline",
        "description": "Submission deadline for a trip (14 days before departure) and whether it is too late.",
        "input_schema": {
            "type": "object",
            "properties": {
                "departure": {"type": "string", "description": "YYYY-MM-DD"},
            },
            "required": ["departure"],
        },
    },
    {
        "name": "check_trip_details",
        "description": "Before drafting an itinerary: compare the trip details gathered so far with the "
                       "form's required fields. Returns the questions to ask for missing fields and the "
                       "fields to confirm because you filled them in yourself.",
        "input_schema": {
            "type": "object",
            "properties": {
                "details": {"type": "object", "description": (
                    "Known details. Keys: " + ", ".join(REQUIRED) + ", registration_fee_amount, "
                    "registration_fee_url, overnight_details. registration_fee_type is one of "
                    "online/cash/none/other; lodging_type is hotel/free_stay/day_trip; going and "
                    "transport_types are lists. Leave out anything you don't know.")},
                "guessed": {"type": "array", "items": {"type": "string"},
                            "description": "Keys you filled in from context rather than from the treasurer"},
            },
            "required": ["details"],
        },
    },
    {
        "name": "build_itinerary",
        "description": "Write the itinerary draft in the form's six sections (Markdown) and return it. "
                       "Club info comes from the club config. Missing required fields come out as "
                       "'TODO: verify', and so do fields listed in `unconfirmed`.",
        "input_schema": {
            "type": "object",
            "properties": {
                "trip": {"type": "object", "description": (
                    "Everything known about the trip: the check_trip_details keys, plus roster_file, "
                    "drivers, funds_answer (from trip_cost), mileage, transport_comments, "
                    "registration_fee_comments, hotel_name, hotel_address, hotel_phone, hotels_com_link, "
                    "check_in_date, nights, rate_per_night, room_type, rooms, reservation_names, "
                    "gas_reimbursement, rental_vehicle_type, vehicles, airline, ticket_rate, "
                    "departing_flight, returning_flight, and unconfirmed (list of keys not yet confirmed).")},
            },
            "required": ["trip"],
        },
    },
    {
        "name": "request_review",
        "description": "Mark the saved itinerary as shown to the treasurer for review. Call after "
                       "build_itinerary, show them the Markdown, then wait. It is NOT final yet.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "approve_itinerary",
        "description": "Record the treasurer's approval. Pass their reply word for word; it only counts "
                       "if it is exactly 'approve'. Never call this on your own or for anything else.",
        "input_schema": {
            "type": "object",
            "properties": {"treasurer_reply": {"type": "string", "description": "The treasurer's exact reply"}},
            "required": ["treasurer_reply"],
        },
    },
    {
        "name": "request_changes",
        "description": "The treasurer wants changes. Returns which step to redo; then rebuild the "
                       "itinerary and call request_review again.",
        "input_schema": {
            "type": "object",
            "properties": {
                "section": {"type": "integer", "description": "Itinerary section 1-6 the change affects"},
                "note": {"type": "string", "description": "What they want changed"},
            },
            "required": ["section", "note"],
        },
    },
    {
        "name": "build_roster",
        "description": "Write the travel roster file (players only, 'Last, First, CWID') and, if vehicles "
                       "is given, pick one driver per vehicle from Approved Drivers who are on the trip.",
        "input_schema": {
            "type": "object",
            "properties": {
                "going": {"type": "array", "items": {"type": "string"},
                          "description": "'First Last' of everyone on the trip, players and coaches. "
                                         "Omit to put every player on the roster."},
                "vehicles": {"type": "integer", "description": "Number of vehicles that need a driver"},
            },
        },
    },
    {
        "name": "research_mileage",
        "description": "Driving distance from campus to the destination (form section 5, Mileage to "
                       "Destination). Returns route options, a recommendation with why, and a map link "
                       "to verify. Origin defaults to the club's home city.",
        "input_schema": {
            "type": "object",
            "properties": {
                "destination": {"type": "string", "description": "Facility/city/zip, e.g. 'Boulder, CO 80309'"},
                "origin": {"type": "string", "description": "Optional; defaults to the club's home city"},
            },
            "required": ["destination"],
        },
    },
    {
        "name": "research_hotels",
        "description": "Live hotel options (name, address, rate per room per night, room type, whether "
                       "breakfast is included) with a recommendation and why. Prefer this to "
                       "estimate_hotel. No phone number is available; the treasurer finds the phone "
                       "and hotels.com link manually.",
        "input_schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "check_in": {"type": "string", "description": "YYYY-MM-DD"},
                "check_out": {"type": "string", "description": "YYYY-MM-DD"},
                "rooms": {"type": "integer"},
                "adults": {"type": "integer", "description": "Number of people staying"},
                "prefer_breakfast": {"type": "boolean", "description": "Prefer hotels with breakfast (default true)"},
            },
            "required": ["city", "check_in", "check_out", "rooms", "adults"],
        },
    },
    {
        "name": "research_flights",
        "description": "Live round-trip flight options (airline, flight numbers, rate per ticket, "
                       "returning flight for the recommended one) with a recommendation and why. "
                       "Prefer this to estimate_flights.",
        "input_schema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "Airport code, e.g. DEN"},
                "destination": {"type": "string", "description": "Airport code, e.g. PHX"},
                "depart": {"type": "string", "description": "YYYY-MM-DD"},
                "return_date": {"type": "string", "description": "YYYY-MM-DD"},
                "travelers": {"type": "integer"},
            },
            "required": ["origin", "destination", "depart", "return_date", "travelers"],
        },
    },
    {
        "name": "research_vehicles",
        "description": "Live rental vehicle options mapped to the form's types (Compact, Full Size, "
                       "Minivan, Large SUV, 12-Passenger Van): price per vehicle, vehicles needed for the "
                       "headcount, total, with a recommendation and why. Prefer this to estimate_rental_car. "
                       "Must still be booked through enterprise.com. Prefers fewer vehicles and only "
                       "recommends options with enough Approved Drivers going (coaches may drive).",
        "input_schema": {
            "type": "object",
            "properties": {
                "place": {"type": "string", "description": "Pickup place, e.g. 'Phoenix Sky Harbor Airport'"},
                "pickup": {"type": "string", "description": "YYYY-MM-DD"},
                "dropoff": {"type": "string", "description": "YYYY-MM-DD"},
                "travelers": {"type": "integer", "description": "Headcount to seat"},
                "going": {"type": "array", "items": {"type": "string"},
                          "description": "'First Last' of everyone on the trip, players AND coaches "
                                         "(same list as build_roster). Omit for every player. Used to "
                                         "check there are enough Approved Drivers, one per vehicle; "
                                         "coaches may drive."},
            },
            "required": ["place", "pickup", "dropoff", "travelers"],
        },
    },
    {
        "name": "estimate_flights",
        "description": "ESTIMATE round-trip flight cost. Not a real quote; returns a range and a link to verify.",
        "input_schema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "Airport code, e.g. DEN"},
                "destination": {"type": "string", "description": "Airport code, e.g. PHX"},
                "depart": {"type": "string", "description": "YYYY-MM-DD"},
                "return_date": {"type": "string", "description": "YYYY-MM-DD"},
                "travelers": {"type": "integer"},
            },
            "required": ["origin", "destination", "depart", "return_date", "travelers"],
        },
    },
    {
        "name": "estimate_hotel",
        "description": "ESTIMATE lodging cost. Real booking must go through hotels.com.",
        "input_schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "check_in": {"type": "string", "description": "YYYY-MM-DD"},
                "check_out": {"type": "string", "description": "YYYY-MM-DD"},
                "rooms": {"type": "integer"},
            },
            "required": ["city", "check_in", "check_out", "rooms"],
        },
    },
    {
        "name": "estimate_rental_car",
        "description": "ESTIMATE rental car cost. Real booking must go through enterprise.com.",
        "input_schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "pickup": {"type": "string", "description": "YYYY-MM-DD"},
                "dropoff": {"type": "string", "description": "YYYY-MM-DD"},
                "vehicles": {"type": "integer"},
            },
            "required": ["city", "pickup", "dropoff", "vehicles"],
        },
    },
]


def run_tool(name: str, args: dict) -> str:
    est = get_estimator()
    d = date.fromisoformat
    try:
        if name == "budget_summary":
            out = budget.summary(BUDGET_PATH, RESERVE, args.get("semester"))
        elif name == "can_afford":
            out = budget.can_afford(BUDGET_PATH, args["cost"], RESERVE,
                                    args.get("semester"), args.get("tournament"))
        elif name == "trip_cost":
            out = trip_cost(BUDGET_PATH, args.get("semester"), args.get("tournament"),
                            args.get("registration", 0), args.get("lodging", 0),
                            args.get("transport", 0), args.get("flights", 0), RESERVE)
        elif name == "check_deadline":
            out = check_deadline(d(args["departure"]))
        elif name == "check_trip_details":
            out = check_trip_details(args["details"], args.get("guessed"))
        elif name == "build_itinerary":
            text = build_itinerary(args["trip"], load_club_config())
            os.makedirs(os.path.dirname(ITINERARY_PATH) or ".", exist_ok=True)
            with open(ITINERARY_PATH, "w", encoding="utf-8") as f:
                f.write(text)
            out = {"itinerary_file": ITINERARY_PATH, "itinerary": text}
        elif name in ("request_review", "approve_itinerary", "request_changes"):
            with open(ITINERARY_PATH, encoding="utf-8") as f:
                text = f.read()
            if name == "request_review":
                out = review.request_review(REVIEW_PATH, text)
            elif name == "approve_itinerary":
                out = review.approve(REVIEW_PATH, text, args["treasurer_reply"])
            else:
                out = review.request_changes(REVIEW_PATH, text, args["section"], args["note"])
        elif name == "build_roster":
            going = args.get("going")
            out = build_roster(BUDGET_PATH, going)
            out["roster_file"] = write_roster(out["roster"], ROSTER_PATH)
            if args.get("vehicles"):
                out.update(pick_drivers(BUDGET_PATH, going or [], args["vehicles"]))
        elif name == "research_mileage":
            out = research_mileage(args.get("origin") or load_club_config()["home_city"], args["destination"])
        elif name == "research_hotels":
            out = research_hotels(args["city"], d(args["check_in"]), d(args["check_out"]),
                                  args["rooms"], args["adults"], args.get("prefer_breakfast", True))
        elif name == "research_flights":
            out = research_flights(args["origin"], args["destination"], d(args["depart"]),
                                   d(args["return_date"]), args["travelers"])
        elif name == "research_vehicles":
            out = research_vehicles(args["place"], d(args["pickup"]), d(args["dropoff"]), args["travelers"],
                                    drivers=drivers_on_trip(BUDGET_PATH, args.get("going")))
        elif name == "estimate_flights":
            out = est.flight(args["origin"], args["destination"], d(args["depart"]),
                             d(args["return_date"]), args["travelers"]).to_dict()
        elif name == "estimate_hotel":
            out = est.hotel(args["city"], d(args["check_in"]), d(args["check_out"]), args["rooms"]).to_dict()
        elif name == "estimate_rental_car":
            out = est.car(args["city"], d(args["pickup"]), d(args["dropoff"]), args["vehicles"]).to_dict()
        else:
            return json.dumps({"error": f"unknown tool {name}"})
    except Exception as e:  # return errors to the model instead of crashing the loop
        return json.dumps({"error": str(e)})
    return json.dumps(format_money(out), default=str)
