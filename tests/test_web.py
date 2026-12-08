"""The web server and chat layer, with a stand-in for Claude (no network)."""
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from treasurer.planner import Plan
from treasurer.sources import SampleData
from web import chat
from web.server import create_app, render

from tests.test_planner import REAL, TODAY, fake_map

SID = "test-session-1"


def text_turn(messages, text):
    messages.append({"role": "assistant", "content": [{"type": "text", "text": text}]})
    return text


def fake_reply(messages, *, system, tools, runner):
    if tools[0]["name"] == "fill_trip_form":
        result = runner("fill_trip_form", {"city_state": "Phoenix, AZ", "zip": "85004",
                                           "start_date": "2027-01-09", "travel_mode": "fly",
                                           "guessed": ["zip"]})
        assert "still_blank" in json.loads(result)
    return text_turn(messages, "**Done** <script>alert(1)</script>")


@pytest.fixture
def client(tmp_path):
    book = tmp_path / "budget.xlsx"  # approving writes to the workbook
    book.write_bytes(Path(REAL).read_bytes())
    app = create_app(budget_path=str(book), fetch_factory=SampleData, geo_fetch=fake_map,
                     reply=fake_reply, today=TODAY, out_root=str(tmp_path))
    return TestClient(app, base_url="http://127.0.0.1")


def post(client, path, **body):
    return client.post(path, json={"session": SID, **body})


def test_other_host_names_are_refused(client):
    assert client.get("/api/config", headers={"host": "evil.example"}).status_code == 400


def test_non_json_posts_are_refused(client):
    r = client.post("/api/reset", content='{"session":"x"}', headers={"content-type": "text/plain"})
    assert r.status_code == 415


def test_config_lists_names_without_cwids(client):
    people = client.get("/api/config").json()["people"]
    assert people and all(set(p) == {"name", "role", "driver"} for p in people)


def test_chat_renders_markdown_but_never_raw_html(client):
    html = post(client, "/api/chat", mode="budget", text="can we afford a tent?").json()["html"]
    assert "<strong>Done</strong>" in html and "<script>" not in html
    assert "<img" not in render("![x](https://example.com/p.png)")


def test_planner_chat_fills_blanks_and_marks_guesses(client):
    out = post(client, "/api/chat", mode="planner", text="Phoenix, Jan 9, flying", form={}).json()
    assert out["filled"]["zip"] == "85004" and out["guessed"] == ["zip"]


def test_budget_mode_only_gets_money_tools():
    assert [t["name"] for t in chat.BUDGET_TOOLS] == ["budget_summary", "can_afford"]


def test_a_cut_off_turn_is_not_remembered():
    history = []

    def cut_off(messages, **kw):
        messages.append({"role": "assistant", "content": [{"type": "tool_use", "name": "x"}]})
        return "Stopped: too many tool turns."
    chat.budget_chat(history, "hello", reply=cut_off, today=date(2026, 12, 7))
    assert history == []
    chat.budget_chat(history, "hello", reply=lambda m, **kw: text_turn(m, "hi"))
    assert [m["role"] for m in history] == ["user", "assistant"]


def test_each_message_sends_the_conversation_so_far(tmp_path):
    sent = []

    def recording(messages, **kw):
        sent.append([m["content"] for m in messages if m["role"] == "user"])
        return text_turn(messages, f"answer {len(sent)}")

    app = create_app(budget_path=REAL, reply=recording, today=TODAY, out_root=str(tmp_path))
    client = TestClient(app, base_url="http://127.0.0.1")

    post(client, "/api/chat", mode="budget", text="first")
    post(client, "/api/chat", mode="budget", text="second")
    assert sent[-1] == ["first", "second"]
    post(client, "/api/chat", mode="planner", text="a trip", form={})
    assert len(sent[-1]) == 1  # the two modes keep separate conversations
    post(client, "/api/reset", mode="budget")  # "New chat"
    post(client, "/api/chat", mode="budget", text="third")
    assert sent[-1] == ["third"]


def test_new_chat_during_a_reply_stays_cleared(tmp_path):
    sent = []

    def reset_while_thinking(messages, **kw):
        sent.append([m["content"] for m in messages if m["role"] == "user"])
        if len(sent) == 1:
            assert post(client, "/api/reset", mode="budget").status_code == 200  # "New chat"
        return text_turn(messages, "late answer")

    app = create_app(budget_path=REAL, reply=reset_while_thinking, today=TODAY,
                     out_root=str(tmp_path))
    client = TestClient(app, base_url="http://127.0.0.1")
    post(client, "/api/chat", mode="budget", text="first")
    post(client, "/api/chat", mode="budget", text="second")
    assert sent[-1] == ["second"]


def test_planner_chat_survives_results_that_cannot_be_summed_up(client, monkeypatch):
    make_draft(client)

    def broken(self, rate):
        raise KeyError("rate_per_night")
    monkeypatch.setattr(Plan, "summary_for_chat", broken)
    r = post(client, "/api/chat", mode="planner", text="which is cheapest?", form={})
    assert r.status_code == 200 and r.json()["html"]


def test_planner_chat_ranks_with_the_page_slider(client, monkeypatch):
    make_draft(client)
    rates = []
    monkeypatch.setattr(Plan, "summary_for_chat", lambda self, rate: rates.append(rate))
    post(client, "/api/chat", mode="planner", text="which is first?", form={}, rate=0)
    assert rates == [0]


def make_draft(client):
    people =[p["name"] for p in client.get("/api/config").json()["people"]]
    form = {"tournament_name": "New Years Fest", "competition_type": "Club",
            "facility": "Sample Fields", "street": "100 Sample Way",
            "city_state": "Phoenix, AZ", "zip": "85004",
            "start_date": "2027-01-09", "start_time": "09:00", "end_date": "2027-01-10",
            "end_time": "15:00", "days_before": 1, "days_after": 0, "going": people,
            "travel_mode": "fly", "lodging": "hotel", "rooms": 2, "breakfast": True}
    out = post(client, "/api/search", form=form).json()
    assert out["view"]["flights"] and out["view"]["hotels"]
    out = post(client, "/api/pick", category="flight", id=out["view"]["suggested"]["flight"]).json()
    post(client, "/api/pick", category="return", id="0")
    post(client, "/api/pick", category="car", id=out["view"]["suggested"]["car"])
    out = post(client, "/api/pick", category="hotel", id=out["view"]["suggested"]["hotel"]).json()
    assert out["unpicked"] == [] and out["quote"]["total"] > 0

    return post(client, "/api/itinerary", paperwork={"registration_fee_type": "online",
                "registration_fee_amount": 300, "registration_fee_url": "javascript:alert(1)"}).json()


def download(client, name):
    return client.get(f"/api/download/{SID}/{name}")


def test_full_walk_from_form_to_approved_itinerary(client):
    draft = make_draft(client)
    assert draft["status"] == "pending_review" and "<h" in draft["html"]
    assert draft["booking"][0]["url"].startswith("https://")
    before = download(client, "itinerary.md")
    assert "DRAFT" in before.headers["content-disposition"] and "(DRAFT)" in before.text
    assert post(client, "/api/approve").json()["final"] is True
    after = download(client, "itinerary.md")
    assert "DRAFT" not in after.headers["content-disposition"] and "(DRAFT)" not in after.text
    assert "Travel Itinerary" in after.text
    roster = download(client, "travel_roster.txt")
    assert roster.status_code == 200 and "attachment" in roster.headers["content-disposition"]
    assert roster.text.strip()
    assert download(client, "review.json").status_code == 404


def test_needs_changes_blocks_approval_until_rebuilt(client):
    make_draft(client)
    out = post(client, "/api/changes", section=4, note="closer hotel").json()
    assert out["status"] == "changes_requested" and out["final"] is False
    assert post(client, "/api/approve").json()["final"] is False
    assert "DRAFT" in download(client, "itinerary.md").headers["content-disposition"]
    post(client, "/api/itinerary")
    assert post(client, "/api/approve").json()["final"] is True


def test_blank_form_gives_a_readable_message(client):
    r = post(client, "/api/search", form={"city_state": "Phoenix, AZ"})
    assert r.status_code == 400 and "tournament name" in r.json()["detail"]
    assert "street" in r.json()["detail"]
