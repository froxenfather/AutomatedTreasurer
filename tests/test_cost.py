import json

from treasurer import tools
from treasurer.cost import FUNDS_NO, FUNDS_YES, trip_cost


def test_totals_add_up(test_workbook):
    out = trip_cost(test_workbook, "Fall 2026", registration=300, lodging=400.5,
                    transport=200, flights=0)
    assert out["total"] == 900.5


def test_affordable_trip_says_yes(test_workbook):
    # Fixture Fall ending is 1,480, so 900.50 leaves 579.50.
    out = trip_cost(test_workbook, "Fall 2026", registration=300, lodging=400.5, transport=200)
    assert out["affordable"] is True
    assert out["remaining_after"] == 579.5
    assert out["funds_answer"] == FUNDS_YES


def test_too_expensive_trip_says_no(test_workbook):
    out = trip_cost(test_workbook, "Fall 2026", flights=2000)
    assert out["affordable"] is False
    assert out["funds_answer"] == FUNDS_NO


def test_uses_can_afford_replace_rule(test_workbook):
    # "Test Cup" is already estimated at 700, so a 900 total only adds 200: 1,480 - 200 = 1,280.
    out = trip_cost(test_workbook, "Fall 2026", "Test Cup", registration=300, lodging=600)
    assert out["remaining_after"] == 1280.0


def test_tool_formats_money(monkeypatch, test_workbook):
    monkeypatch.setattr(tools, "BUDGET_PATH", test_workbook)
    out = json.loads(tools.run_tool("trip_cost", {"semester": "Fall 2026", "registration": 300}))
    assert out["total"] == "$300.00"
    assert out["registration"] == "$300.00"
    assert out["funds_answer"] == FUNDS_YES
