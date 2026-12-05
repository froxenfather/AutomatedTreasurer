import json

from treasurer import tools
from treasurer.money import format_money, money


def test_money():
    assert money(12540.0) == "$12,540.00"
    assert money(-988) == "-$988.00"
    assert money(0) == "$0.00"


def test_only_money_fields_change():
    out = format_money({"cost": 250, "travelers": 3, "affordable": True,
                        "balances": [{"estimated_ending_after": 12540.0}],
                        "replaces_existing_estimate": None})
    assert out == {"cost": "$250.00", "travelers": 3, "affordable": True,
                   "balances": [{"estimated_ending_after": "$12,540.00"}],
                   "replaces_existing_estimate": None}


def test_tool_result_is_formatted(monkeypatch, test_workbook):
    monkeypatch.setattr(tools, "BUDGET_PATH", test_workbook)
    out = json.loads(tools.run_tool("can_afford", {"cost": 250, "semester": "Fall 2026"}))
    assert out["cost"] == "$250.00"
    assert out["remaining_after"] == "$1,230.00"


def test_trip_cost_columns_are_money():
    out = format_money({"tournament": "Test Cup", "Bid Fee": 300, "Hotels": 400.5})
    assert out == {"tournament": "Test Cup", "Bid Fee": "$300.00", "Hotels": "$400.50"}
