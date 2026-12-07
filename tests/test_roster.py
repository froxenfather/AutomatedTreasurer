import json

from treasurer import tools
from treasurer.roster import build_roster, pick_drivers, write_roster


def test_roster_format_is_last_first_cwid(test_workbook):
    out = build_roster(test_workbook)
    assert out["roster"] == ["Archer, Ann, 20000001", "Baker, Bob, 20000002", "Cole, Cy, 20000003"]


def test_roster_has_no_coaches(test_workbook):
    # Dee Dunn is a coach, so she is left off and reported back.
    out = build_roster(test_workbook, ["Ann Archer", "Dee Dunn"])
    assert out["roster"] == ["Archer, Ann, 20000001"]
    assert out["not_players"] == ["Dee Dunn"]


def test_drivers_only_from_approved_drivers(test_workbook):
    # Bob is going but not approved, so only Ann and Dee can drive.
    out = pick_drivers(test_workbook, ["Ann Archer", "Bob Baker", "Dee Dunn"], 2)
    assert set(out["drivers"]) <= {"Ann Archer", "Dee Dunn"}
    assert out["enough_drivers"] is True


def test_not_enough_drivers_is_flagged(test_workbook):
    out = pick_drivers(test_workbook, ["Ann Archer", "Bob Baker"], 2)
    assert out["drivers"] == ["Ann Archer"]
    assert out["enough_drivers"] is False
    assert out["missing_drivers"] == 1


def test_roster_file(tmp_path):
    path = write_roster(["Archer, Ann, 20000001"], str(tmp_path / "roster.txt"))
    assert open(path).read() == "Last Name, First Name, CWID\nArcher, Ann, 20000001\n"


def test_tool_builds_roster_and_drivers(monkeypatch, test_workbook, tmp_path):
    monkeypatch.setattr(tools, "BUDGET_PATH", test_workbook)
    monkeypatch.setattr(tools, "ROSTER_PATH", str(tmp_path / "roster.txt"))
    out = json.loads(tools.run_tool("build_roster", {"going": ["Ann Archer", "Dee Dunn"], "vehicles": 2}))
    assert out["roster"] == ["Archer, Ann, 20000001"]
    assert out["drivers"] == ["Ann Archer", "Dee Dunn"]
    assert (tmp_path / "roster.txt").exists()
