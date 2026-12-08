"""Address suggestions, with made-up Google responses (no network, no key)."""
import io
import json

import pytest
from fastapi.testclient import TestClient

from treasurer import places
from web.server import create_app

TOKEN = "session-token-1"


def part(kind, long, short=None):
    return {"types": [kind], "longText": long, "shortText": short or long}


FULL = [part("street_number", "1700"), part("route", "105th Avenue Northeast", "105th Ave NE"),
        part("locality", "Blaine"), part("administrative_area_level_1", "Minnesota", "MN"),
        part("postal_code", "55449")]


def fake_google(calls, components=FULL):
    def fetch(path, body=None, mask=None):
        calls.append((path, body, mask))
        if path == "/places:autocomplete":
            return {"suggestions": [
                {"queryPrediction": {"text": {"text": "sports near me"}}},
                {"placePrediction": {"placeId": "place-1", "structuredFormat": {
                    "mainText": {"text": "Sample Sports Center"},
                    "secondaryText": {"text": "Blaine, MN, USA"}}}}]}
        return {"addressComponents": components}
    return fetch


def test_suggestions_are_places_in_the_us():
    calls = []
    out = places.suggest("sample sp", TOKEN, fake_google(calls))
    assert out == [{"id": "place-1", "name": "Sample Sports Center", "area": "Blaine, MN, USA"}]
    assert calls[0][1] == {"input": "sample sp", "sessionToken": TOKEN,
                           "includedRegionCodes": ["us"]}


def test_address_is_split_for_the_form():
    calls = []
    assert places.address("place-1", TOKEN, fake_google(calls)) == {
        "street": "1700 105th Ave NE", "city_state": "Blaine, MN", "zip": "55449",
        "has_number": True}
    path, body, mask = calls[0]
    assert path == f"/places/place-1?sessionToken={TOKEN}" and body is None
    assert mask == "addressComponents"  # asking for more costs more


def test_a_place_without_a_street_number_is_flagged():
    out = places.address("place-1", TOKEN, fake_google([], FULL[1:]))
    assert out["street"] == "105th Ave NE" and out["has_number"] is False
    assert places.address("place-1", TOKEN, fake_google([], FULL[2:]))["street"] == ""


def test_the_key_travels_in_a_header_not_the_address(monkeypatch):
    sent = []

    def urlopen(request, timeout):
        sent.append(request)
        return io.BytesIO(json.dumps({}).encode())

    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    monkeypatch.setattr(places.urllib.request, "urlopen", urlopen)
    places.google("/places/x", mask="addressComponents")
    assert "test-key" not in sent[0].full_url
    assert sent[0].get_header("X-goog-api-key") == "test-key"


def client_for(tmp_path, **kw):
    return TestClient(create_app(out_root=str(tmp_path), **kw), base_url="http://127.0.0.1")


def post(client, path, **body):
    return client.post(path, json={"session": "test-session-1", **body})


def test_the_page_gets_suggestions_through_the_server(tmp_path):
    calls = []
    client = client_for(tmp_path, places_fetch=fake_google(calls))
    assert post(client, "/api/places", query="sa", token=TOKEN).json() == {"suggestions": []}
    assert calls == []  # too short to be worth a lookup
    found = post(client, "/api/places", query="sample sp", token=TOKEN).json()["suggestions"]
    picked = post(client, "/api/place", id=found[0]["id"], token=TOKEN).json()
    assert picked["zip"] == "55449"
    assert post(client, "/api/place", id="../places:autocomplete", token=TOKEN).status_code == 400


def test_without_a_key_the_form_stays_manual(tmp_path, monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GOOGLE_MAPS_API_KEY"):
        places.suggest("sample sp", TOKEN)
    assert places.available() is False
    r = post(client_for(tmp_path), "/api/places", query="sample sp", token=TOKEN)
    assert r.status_code == 400 and "GOOGLE_MAPS_API_KEY" in r.json()["detail"]
