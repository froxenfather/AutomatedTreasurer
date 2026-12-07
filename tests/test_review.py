import json

import pytest

from treasurer import review, tools

TEXT = "# Travel Itinerary (DRAFT)\n- a\n"


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "review.json")


def test_new_itinerary_is_not_final(path):
    assert review.status(path, TEXT) == review.DRAFT
    with pytest.raises(PermissionError):
        review.require_final(path, TEXT)


def test_pending_is_not_final(path):
    review.request_review(path, TEXT)
    with pytest.raises(PermissionError):
        review.require_final(path, TEXT)


def test_cannot_approve_without_review_first(path):
    assert review.approve(path, TEXT, "approve")["final"] is False


@pytest.mark.parametrize("reply", ["looks good", "approve but change the hotel", "do not approve", "", "yes"])
def test_only_exact_approve_counts(path, reply):
    review.request_review(path, TEXT)
    assert review.approve(path, TEXT, reply)["final"] is False
    with pytest.raises(PermissionError):
        review.require_final(path, TEXT)


@pytest.mark.parametrize("reply", ["approve", "Approve", " APPROVED. "])
def test_approve_makes_final(path, reply):
    review.request_review(path, TEXT)
    assert review.approve(path, TEXT, reply)["final"] is True
    review.require_final(path, TEXT)


def test_edit_after_approval_reverts_to_draft(path):
    review.request_review(path, TEXT)
    review.approve(path, TEXT, "approve")
    with pytest.raises(PermissionError):
        review.require_final(path, TEXT + "- changed\n")


def test_changes_loop_back_to_step(path):
    review.request_review(path, TEXT)
    r = review.request_changes(path, TEXT, 4, "cheaper hotel")
    assert r["final"] is False and "hotel" in r["redo"]
    assert review.approve(path, TEXT, "approve")["final"] is False  # must re-request review


def test_tools_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "ITINERARY_PATH", str(tmp_path / "it.md"))
    monkeypatch.setattr(tools, "REVIEW_PATH", str(tmp_path / "rv.json"))
    (tmp_path / "it.md").write_text(TEXT, encoding="utf-8")
    call = lambda n, a=None: json.loads(tools.run_tool(n, a or {}))
    assert call("approve_itinerary", {"treasurer_reply": "approve"})["final"] is False
    call("request_review")
    assert call("approve_itinerary", {"treasurer_reply": "approve"})["final"] is True
