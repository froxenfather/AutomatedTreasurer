import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def test_workbook():
    return str(ROOT / "tests" / "fixtures" / "budget_test.xlsx")
