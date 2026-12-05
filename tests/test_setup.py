from treasurer import budget


def test_fixture_workbook_loads(test_workbook):
    semesters = budget.load(test_workbook)["semesters"]
    # 1000 + 10*100*0.88 + 500 - 200 - 700
    assert semesters["Fall 2026"]["Estimated"]["ending_balance"] == 1480.0
