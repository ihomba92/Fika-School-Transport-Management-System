"""GET /places/address: a street name for a map pin, from OpenStreetMap's
Nominatim. The tests never call the real service."""

import pytest
import requests

from app import places
from conftest import bearer, log_in
from contract import assert_matches_contract

ADDRESS = "/api/v1/places/address"

# What Nominatim answers for a pin on Argwings Kodhek Rd (shortened).
KILIMANI = {
    "name": "",
    "display_name": "Argwings Kodhek Road, Kilimani, Nairobi, Kenya",
    "address": {
        "road": "Argwings Kodhek Road",
        "suburb": "Kilimani",
        "city": "Nairobi",
        "country": "Kenya",
    },
}


@pytest.fixture
def geocoder(monkeypatch):
    """Replaces the call to Nominatim; records what was asked."""
    asked = []

    def fake(latitude, longitude, url, user_agent):
        asked.append((latitude, longitude, user_agent))
        return fake.answer

    fake.answer = KILIMANI
    fake.asked = asked
    places._cached.cache_clear()
    monkeypatch.setattr(places, "_ask", fake)
    yield fake
    places._cached.cache_clear()


def test_a_pin_becomes_a_street_and_area(client, accounts, geocoder):
    parent = bearer(log_in(client))
    response = client.get(f"{ADDRESS}?lat=-1.29021&lng=36.78004", headers=parent)
    assert response.status_code == 200
    assert_matches_contract(response, "/places/address")
    assert response.get_json() == {"address": "Argwings Kodhek Road, Kilimani"}
    assert geocoder.asked[0][2].startswith("Fika school transport")


def test_the_same_spot_is_asked_only_once(client, accounts, geocoder):
    parent = bearer(log_in(client))
    client.get(f"{ADDRESS}?lat=-1.290211&lng=36.780041", headers=parent)
    client.get(f"{ADDRESS}?lat=-1.290212&lng=36.780042", headers=parent)  # within 1 m
    assert len(geocoder.asked) == 1


def test_nothing_found_is_204_and_the_parent_types_it(client, accounts, geocoder):
    geocoder.answer = None
    parent = bearer(log_in(client))
    assert client.get(f"{ADDRESS}?lat=-1.3&lng=36.8", headers=parent).status_code == 204


def test_a_pin_must_be_on_the_map(client, accounts, geocoder):
    parent = bearer(log_in(client))
    response = client.get(f"{ADDRESS}?lat=95&lng=36.8", headers=parent)
    assert response.status_code == 422
    assert response.get_json()["error"]["fields"] == {"lat": "Place the pin on the map"}
    assert client.get(ADDRESS, headers=parent).status_code == 422
    assert geocoder.asked == []


def test_only_signed_in_users(client, accounts, geocoder):
    assert client.get(f"{ADDRESS}?lat=-1.3&lng=36.8").status_code == 401


# ── short_address ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        ({"road": "Ngong Road", "neighbourhood": "Adams Arcade"}, "Ngong Road, Adams Arcade"),
        ({"residential": "Kileleshwa Estate", "suburb": "Kileleshwa"},
         "Kileleshwa Estate, Kileleshwa"),
        ({"building": "Yaya Centre", "suburb": "Kilimani"}, "Yaya Centre, Kilimani"),
        ({"suburb": "Kilimani"}, "Kilimani"),
        ({"road": "Kilimani", "suburb": "Kilimani"}, "Kilimani"),
        ({"country": "Kenya"}, None),
    ],
)  # fmt: skip
def test_a_short_address_a_driver_can_find(parts, expected):
    assert places.short_address({"address": parts}) == expected


# ── The call itself ───────────────────────────────────────────────────────


def test_a_failed_call_is_no_address(app, monkeypatch):
    def broken(*args, **kwargs):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(places.requests, "get", broken)
    monkeypatch.setattr(places, "ONE_SECOND", 0)
    places._cached.cache_clear()
    with app.app_context():
        assert places.address_at(-1.29, 36.78) is None
    places._cached.cache_clear()


def test_at_most_one_request_a_second(app, monkeypatch):
    sent = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return KILIMANI

    def get(url, params, headers, timeout):
        sent.append(places.time.monotonic())
        return Answer()

    monkeypatch.setattr(places.requests, "get", get)
    places._cached.cache_clear()
    with app.app_context():
        places.address_at(-1.20, 36.70)
        places.address_at(-1.21, 36.71)
    places._cached.cache_clear()
    assert sent[1] - sent[0] >= 0.99
