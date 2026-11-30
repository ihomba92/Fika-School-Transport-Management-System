"""Admin · Fleet, trip times: GET, POST, PUT and DELETE /admin/trip-times."""

import pytest

from app.extensions import db
from app.models import TripTime
from conftest import bearer, log_in
from contract import assert_matches_contract

TRIP_TIMES = "/api/v1/admin/trip-times"
LATE_PICKUP = {
    "name": "Late pickup",
    "run": "morning",
    "time": "09:30",
    "firstGrade": "PP1",
    "lastGrade": "PP2",
}


@pytest.fixture
def admin(client, accounts, trip_times):
    """Headers for the sample admin, with the four starting trip times saved."""
    return bearer(log_in(client, "admin@example.com"))


# ── Who may call ──────────────────────────────────────────────────────────


def test_only_admins_see_trip_times(client, accounts):
    assert client.get(TRIP_TIMES).status_code == 401
    parent = bearer(log_in(client))
    response = client.get(TRIP_TIMES, headers=parent)
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "WRONG_ROLE"


# ── GET ───────────────────────────────────────────────────────────────────


def test_lists_pickups_first_each_by_time(client, admin):
    response = client.get(TRIP_TIMES, headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/trip-times")
    data = response.get_json()
    assert [t["name"] for t in data["trips"]] == [
        "Senior pickup",
        "Junior pickup",
        "Junior drop-off",
        "Senior drop-off",
    ]
    assert data["trips"][0] == {
        "id": "trip-senior-pickup",
        "name": "Senior pickup",
        "run": "morning",
        "time": "06:00",
        "firstGrade": "Grade 4",
        "lastGrade": "Grade 9",
        "studentCount": 0,
    }
    # Every grade has a pickup and a drop-off.
    assert data["notes"] == []


# ── POST ──────────────────────────────────────────────────────────────────


def test_adds_a_trip_time(client, accounts):
    admin = bearer(log_in(client, "admin@example.com"))
    response = client.post(TRIP_TIMES, json=LATE_PICKUP, headers=admin)
    assert response.status_code == 201
    assert_matches_contract(response, "/admin/trip-times", "post")
    trip = response.get_json()
    assert trip["id"].startswith("trip-")
    assert trip["time"] == "09:30"
    assert [t["id"] for t in client.get(TRIP_TIMES, headers=admin).get_json()["trips"]] == [
        trip["id"]
    ]


def test_refuses_a_second_pickup_for_the_same_grades(client, admin):
    response = client.post(TRIP_TIMES, json=LATE_PICKUP, headers=admin)
    assert response.status_code == 409
    assert_matches_contract(response, "/admin/trip-times", "post")
    assert response.get_json()["error"] == {
        "code": "GRADES_OVERLAP",
        "message": "Shares grades with Junior pickup. Each grade can have only one pickup time.",
        "fields": None,
    }


def test_a_bad_form_gets_a_message_per_field(client, admin):
    response = client.post(
        TRIP_TIMES, json={**LATE_PICKUP, "name": " ", "time": "9am"}, headers=admin
    )
    assert response.status_code == 422
    assert_matches_contract(response, "/admin/trip-times", "post")
    assert response.get_json()["error"]["fields"] == {
        "name": "Give the trip time a name, such as Junior pickup",
        "time": "Enter a time, such as 06:00",
    }


# ── PUT ───────────────────────────────────────────────────────────────────


def test_changes_a_trip_time(client, admin):
    changed = {
        "name": "Junior pickup",
        "run": "morning",
        "time": "07:45",
        "firstGrade": "PP1",
        "lastGrade": "Grade 3",
    }
    response = client.put(f"{TRIP_TIMES}/trip-junior-pickup", json=changed, headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/trip-times/{tripId}", "put")
    assert response.get_json()["time"] == "07:45"
    assert db.session.get(TripTime, "trip-junior-pickup").starts_at.strftime("%H:%M") == "07:45"


def test_a_trip_time_can_keep_its_own_grades(client, admin):
    """Its own old grades don't count as a clash."""
    same = {
        "name": "Senior pickup",
        "run": "morning",
        "time": "06:15",
        "firstGrade": "Grade 4",
        "lastGrade": "Grade 9",
    }
    response = client.put(f"{TRIP_TIMES}/trip-senior-pickup", json=same, headers=admin)
    assert response.status_code == 200


def test_a_pickup_cant_become_a_drop_off(client, admin):
    as_drop_off = {
        "name": "Senior pickup",
        "run": "evening",
        "time": "16:30",
        "firstGrade": "Grade 4",
        "lastGrade": "Grade 9",
    }
    client.delete(f"{TRIP_TIMES}/trip-senior-dropoff", headers=admin)  # no clash first
    response = client.put(f"{TRIP_TIMES}/trip-senior-pickup", json=as_drop_off, headers=admin)
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "RUN_CHANGE"
    assert response.get_json()["error"]["message"] == (
        "A pickup can’t become a drop-off. Add a new trip time instead."
    )


def test_changing_an_unknown_trip_time(client, admin):
    response = client.put(f"{TRIP_TIMES}/trip-nope", json=LATE_PICKUP, headers=admin)
    assert response.status_code == 404
    assert_matches_contract(response, "/admin/trip-times/{tripId}", "put")
    assert response.get_json()["error"]["message"] == "We could not find that trip time."


# ── DELETE ────────────────────────────────────────────────────────────────


def test_removing_a_trip_time_hides_it_and_keeps_the_record(client, admin):
    response = client.delete(f"{TRIP_TIMES}/trip-senior-dropoff", headers=admin)
    assert response.status_code == 204

    data = client.get(TRIP_TIMES, headers=admin).get_json()
    assert "trip-senior-dropoff" not in [t["id"] for t in data["trips"]]
    assert data["notes"] == [
        "No drop-off time for Grade 4, Grade 5, Grade 6, Grade 7, Grade 8 and Grade 9."
    ]
    assert db.session.get(TripTime, "trip-senior-dropoff").removed_at is not None

    again = client.delete(f"{TRIP_TIMES}/trip-senior-dropoff", headers=admin)
    assert again.status_code == 404
