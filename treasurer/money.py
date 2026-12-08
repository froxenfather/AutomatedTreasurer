"""Show dollar amounts as $12,540.00 in tool results."""
from __future__ import annotations

# Result keys whose values are USD. Other numbers (nights, travelers...) are left alone.
MONEY_KEYS = {
    "initial_balance", "player_dues", "fundraising", "total_revenue", "coach_payroll",
    "equipment", "other_expenses", "tournament_expenses", "total_expenses", "ending_balance",
    "total", "required_reserve", "cost", "replaces_existing_estimate", "net_change_to_plan",
    "headroom_before", "remaining_after", "estimated_ending_before", "estimated_ending_after",
    "low", "high", "cash_on_hand",
    "registration", "lodging", "transport", "flights",
    # Tournament cost columns, named as in the Tournaments tab.
    "Bid Fee", "Hotels", "Rental Cars", "Coach Flights", "CSC", "Other",
}


def money(amount: float) -> str:
    """12540.0 -> '$12,540.00', -988 -> '-$988.00'."""
    amount = round(float(amount), 2)
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f}"


def format_money(value, key: str | None = None):
    """Return a copy of a tool result with every money field formatted."""
    if isinstance(value, dict):
        return {k: format_money(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [format_money(v, key) for v in value]
    if key in MONEY_KEYS and isinstance(value, (int, float)) and not isinstance(value, bool):
        return money(value)
    return value
