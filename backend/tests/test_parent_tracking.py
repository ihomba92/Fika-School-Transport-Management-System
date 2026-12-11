"""The parent's Track page and the child's ride (Module 6, Part 3) on Peter
Otieno's Wednesday: a family whose child rides Bus 03's junior pickup and
junior drop-off."""

from datetime import timedelta

import pytest
from test_driver_trips import JUNIOR_AM, JUNIOR_PM, board, call, mark, riders, start, trip
from test_live_map import send

from app.extensions import db
from app.models import Student, TripPosition
from app.trips.retention import prune_positions
from conftest import bearer, log_in


@pytest.fixture
def family(client, peter):
    """The child on both junior trips, and their parent signed in."""
    child_id = next(
        c
        for c in riders(trip(client, peter, JUNIOR_AM))
        if c in riders(trip(client, peter, JUNIOR_PM))
    )
    child = db.session.get(Student, child_id)
    return child, bearer(log_in(client, child.parent.email))


def track(client, parent, status=200):
    return call(client, parent, "get", "/parent/trip", status, contract="/parent/trip")


def text(client, parent):
    return call(client, parent, "get", "/parent/trip/status", 200, contract="/parent/trip/status")


def test_a_family_without_a_child_on_a_route_has_no_trip(client, accounts):
    parent = bearer(log_in(client))
    assert client.get("/api/v1/parent/trip", headers=parent).status_code == 204
    assert client.get("/api/v1/parent/trip/status", headers=parent).status_code == 204


def test_the_pickup_before_it_starts_then_coming(client, peter, clock, family):
    child, parent = family
    clock.set("07:40")
    found = track(client, parent)
    assert found["kind"] == "morning" and found["trip"]["id"] == "trip-junior-pickup"
    assert found["progress"] == {
        **found["progress"],
        "status": "not-started",
        "lastPassedIndex": -1,
    }
    assert found["bus"]["driver"] is None  # only while on the way
    assert child.name.split()[0] in found["riders"]
    assert found["stops"][-1]["id"] == "school" and found["school"]["position"]
    your_stop = found["yourStopId"]
    assert text(client, parent)["summary"]["phase"] == "not-started"

    clock.set("08:00")
    start(client, peter, JUNIOR_AM)
    send(client, peter, clock, [-1.295, 36.785])
    found = track(client, parent)
    assert found["progress"]["status"] == "on-the-way"
    assert found["progress"]["position"] == [-1.295, 36.785]
    assert found["bus"]["driver"]["name"] == "Peter Otieno"
    status = text(client, parent)
    your_index = [s["id"] for s in found["stops"]].index(your_stop)
    if your_index > 0:
        assert status["summary"]["phase"] == "coming"
        assert status["summary"]["stopsAway"] == your_index
    assert status["bus"]["driver"]["phone"].startswith("+254")


def test_the_ride_home_after_the_pickup(client, peter, clock, family):
    child, parent = family
    clock.set("08:00")
    start(client, peter, JUNIOR_AM)
    for rider in riders(trip(client, peter, JUNIOR_AM)):
        mark(client, peter, JUNIOR_AM, rider, "picked-up")
    clock.set("08:40")
    call(client, peter, "post", f"/driver/trips/{JUNIOR_AM}/end", 204)
    # The pickup ended: the next trip today is the drop-off.
    clock.set("13:30")
    found = track(client, parent)
    assert found["kind"] == "evening" and found["stops"][0]["id"] == "school"
    assert found["school"]["position"] == found["stops"][0]["position"]
    assert text(client, parent)["summary"]["phase"] == "not-started"

    clock.set("14:00")
    for rider in riders(trip(client, peter, JUNIOR_PM)):
        board(client, peter, JUNIOR_PM, rider, "boarded")
    start(client, peter, JUNIOR_PM)
    send(client, peter, clock, [-1.30, 36.78])
    assert text(client, parent)["summary"]["phase"] == "going-home"
    # The office sees where the child is.
    office = bearer(log_in(client, "admin@example.com"))
    page = call(client, office, "get", f"/admin/students/{child.id}", 200,
                contract="/admin/students/{studentId}")  # fmt: skip
    ride = page["today"]["ride"]
    assert (ride["kind"], ride["bus"]["number"]) == ("on-bus", "Bus 03")
    assert ride["stop"]["id"] == found["yourStopId"]

    clock.set("14:20")
    mark(client, peter, JUNIOR_PM, child.id, "dropped-off")
    page = call(client, office, "get", f"/admin/students/{child.id}", 200)
    assert page["today"]["ride"]["kind"] == "dropped-off"
    for rider in riders(trip(client, peter, JUNIOR_PM)):
        if rider != child.id:
            mark(client, peter, JUNIOR_PM, rider, "dropped-off")
    call(client, peter, "post", f"/driver/trips/{JUNIOR_PM}/end", 204)
    status = text(client, parent)
    assert status["summary"]["phase"] == "home" and status["bus"]["driver"] is None


def test_a_child_absent_this_morning_is_not_followed_home(client, peter, clock, family):
    child, parent = family
    clock.set("08:00")
    start(client, peter, JUNIOR_AM)
    mark(client, peter, JUNIOR_AM, child.id, "absent")
    clock.set("13:30")
    found = client.get("/api/v1/parent/trip", headers=parent)
    # The pickup is the only trip left to show, if the child has no sibling home.
    assert found.status_code in (200, 204)
    if found.status_code == 200:
        assert found.get_json()["kind"] == "morning"


# ── Positions are kept 90 days ────────────────────────────────────────────


def test_positions_older_than_90_days_are_deleted(client, peter, clock):
    clock.set("08:00")
    start(client, peter, JUNIOR_AM)
    send(client, peter, clock, [-1.29, 36.78])
    trip_id = db.session.scalar(db.select(TripPosition.trip_id))
    old = clock.at - timedelta(days=91)
    db.session.add(TripPosition(trip_id=trip_id, latitude=-1.2, longitude=36.7, recorded_at=old))
    db.session.commit()
    assert prune_positions() == 1
    assert db.session.scalar(db.select(db.func.count()).select_from(TripPosition)) == 1
