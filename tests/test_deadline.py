import json
from datetime import date, timedelta

from treasurer import tools
from treasurer.deadline import check_deadline

TODAY = date(2027, 3, 1)


def test_13_days_out_is_too_late():
    assert check_deadline(TODAY + timedelta(days=13), TODAY)["too_late"] is True


def test_14_days_or_more_is_ok():
    assert check_deadline(TODAY + timedelta(days=14), TODAY)["too_late"] is False
    assert check_deadline(TODAY + timedelta(days=30), TODAY)["too_late"] is False


def test_deadline_date():
    assert check_deadline(date(2027, 3, 20), TODAY)["submission_deadline"] == "2027-03-06"


def test_tool_returns_deadline():
    out = json.loads(tools.run_tool("check_deadline", {"departure": "2027-03-20"}))
    assert out["submission_deadline"] == "2027-03-06"
