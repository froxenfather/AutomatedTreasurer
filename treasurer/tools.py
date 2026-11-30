"""Tool schemas the Claude agent can call, plus the dispatcher that runs them."""
from __future__ import annotations

import json
import os
from datetime import date

from . import budget
from .estimators import get_estimator

BUDGET_PATH = os.environ.get("BUDGET_PATH", os.path.join("data", "budget.csv"))
RESERVE = float(os.environ.get("BUDGET_RESERVE", "0"))

TOOLS = [
    {
        "name": "budget_summary",
        "description": "Current club balance, planned income/expenses, and how much is available to spend. "
                       "Income not yet received is excluded from available_to_spend.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "can_afford",
        "description": "Check whether the club can afford a purchase of a given total cost (USD).",
        "input_schema": {
            "type": "object",
            "properties": {"cost": {"type": "number"}},
            "required": ["cost"],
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
            out = budget.summary(BUDGET_PATH, RESERVE)
        elif name == "can_afford":
            out = budget.can_afford(BUDGET_PATH, args["cost"], RESERVE)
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
    return json.dumps(out, default=str)
