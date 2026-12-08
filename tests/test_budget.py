import json
from pathlib import Path

import pytest

from treasurer import budget, tools

# Copy of data/budget_v2.xlsx, so edits to the real workbook never break these tests.
REAL = str(Path(__file__).resolve().parent / "fixtures" / "budget_v2_snapshot.xlsx")


def test_totals_match_workbook():
    semesters = budget.load(REAL)["semesters"]
    assert semesters["Fall 2026"]["Estimated"]["ending_balance"] == 14190.0
    assert semesters["Spring 2027"]["Estimated"]["ending_balance"] == 9012.0
    assert semesters["Fall 2026"]["Actual"]["ending_balance"] == 13927.3


def test_5000_spring_trip_is_affordable():
    assert budget.can_afford(REAL, 5000, semester="Spring 2027")["affordable"] is True


def test_10000_spring_trip_is_988_short():
    out = budget.can_afford(REAL, 10000, semester="Spring 2027")
    assert out["affordable"] is False
    assert out["remaining_after"] == -988.0


def test_reestimate_replaces_old_estimate():
    # Spring "Tournament 1" is estimated at 8,750, so a new 9,000 estimate only adds 250.
    out = budget.can_afford(REAL, 9000, semester="Spring 2027", tournament="Tournament 1")
    assert out["replaces_existing_estimate"] == 8750.0
    assert out["net_change_to_plan"] == 250.0
    assert out["remaining_after"] == 8762.0


def test_fall_cost_that_breaks_spring_is_not_affordable():
    # Fall 14,190 - 10,000 = 4,190 is fine, but Spring 9,012 - 10,000 = -988 is not.
    out = budget.can_afford(REAL, 10000, semester="Fall 2026")
    fall, spring = out["balances_by_semester"]
    assert fall["ok"] is True
    assert spring["ok"] is False
    assert out["affordable"] is False


def test_proposed_rows_are_ignored(test_workbook):
    fall = budget.load(test_workbook)["semesters"]["Fall 2026"]["Estimated"]
    # Only the 700 Estimated trip counts, not the 5,000 Proposed one.
    assert fall["tournament_expenses"] == 700.0
    assert fall["ending_balance"] == 1480.0


def test_unknown_semester_raises_clear_error(test_workbook):
    with pytest.raises(ValueError, match="Unknown semester"):
        budget.can_afford(test_workbook, 100, semester="Fall 1999")


def test_run_tool_returns_json(monkeypatch, test_workbook):
    monkeypatch.setattr(tools, "BUDGET_PATH", test_workbook)
    out = json.loads(tools.run_tool("budget_summary", {"semester": "Fall 2026"}))
    assert out["focus_semester"] == "Fall 2026"


def test_run_tool_bad_input_returns_error(monkeypatch, test_workbook):
    monkeypatch.setattr(tools, "BUDGET_PATH", test_workbook)
    assert "error" in json.loads(tools.run_tool("can_afford", {}))
    assert "error" in json.loads(tools.run_tool("can_afford", {"cost": 1, "semester": "Fall 1999"}))
    assert "error" in json.loads(tools.run_tool("no_such_tool", {}))


def test_add_proposed_writes_a_row_that_totals_ignore(tmp_path):
    from datetime import date
    import openpyxl
    book = tmp_path / "b.xlsx"
    book.write_bytes(Path(REAL).read_bytes())
    before = budget.load(str(book))["semesters"]
    costs = {"registration": 400, "lodging": 1200, "transport": 300, "flights": 900}
    out = budget.add_proposed(str(book), "Spring 2027", "Sun Cup", date(2027, 2, 6), costs, "n")
    assert out["total"] == 2800 and out["row"] == 18
    again = budget.add_proposed(str(book), "Spring 2027", "sun  cup", date(2027, 2, 6),
                                {**costs, "lodging": 1000}, "n")
    assert again["row"] == 18  # re-approving overwrites, never duplicates
    data = budget.load(str(book))
    trip = [t for t in data["trips"] if budget._norm(t["tournament"]) == "sun cup"]
    assert len(trip) == 1 and trip[0]["type"] == "Proposed" and trip[0]["total"] == 2600
    assert trip[0]["Other"] == 900 and trip[0]["start_date"] == "2027-02-06"
    assert data["semesters"] == before  # Proposed rows don't change any total
    ws = openpyxl.load_workbook(book)["Tournaments"]
    assert ws.tables["Tournaments"].ref == "A1:L18"
    assert ws["K18"].value == "=SUM(E18:J18)"
