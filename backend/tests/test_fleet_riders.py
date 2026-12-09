"""Fleet's screens count the students (Modules 4 and 5, Part 2): Trip times,
Fleet, Routes and the Schedule, on the sample school at 06:30 on Wednesday
2 Dec 2026.

The expected numbers come from the students themselves and from
app/students/buses.py, which worked out each child's bus before Fleet did,
so the two must agree."""

from datetime import datetime

import pytest
from test_schedule import WEDNESDAY

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.fleet import routes as fleet_routes
from app.fleet.trip_times import current_trip, sort_trips, trip_for
from app.models import PlaceKind, Stage, Student, TripTime
from app.students.buses import bus_of, route_buses
from conftest import bearer, log_in
from contract import assert_matches_contract

API = "/api/v1/admin"
MOMENT = datetime.fromisoformat("2026-12-02T06:30:00+03:00")


@pytest.fixture
def office(client, accounts, trip_times, monkeypatch):
    monkeypatch.setattr(fleet_routes, "now", lambda: MOMENT)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(WEDNESDAY)
    return bearer(log_in(client, "admin@example.com"))


def get(client, office, path):
    response = client.get(f"{API}{path}", headers=office)
    assert response.status_code == 200, response.get_json()
    assert_matches_contract(response, f"/admin{path.split('?')[0]}")
    return response.get_json()


def trips():
    return sort_trips([t.to_dict() for t in db.session.scalars(db.select(TripTime))])


def on_route():
    return db.session.scalars(db.select(Student).where(Student.stage == Stage.ON_ROUTE)).all()


def rides(student, trip):
    run = trip["run"]
    return (
        run in student.plan.runs
        and getattr(student, f"{run}_route_id") is not None
        and trip_for(trips(), run, student.grade) == trip
    )


# ── Trip times ────────────────────────────────────────────────────────────


def test_trip_times_count_who_rides_each(client, office):
    answer = get(client, office, "/trip-times")
    counts = {t["id"]: t["studentCount"] for t in answer["trips"]}
    expected = {t["id"]: sum(rides(s, t) for s in on_route()) for t in trips()}
    assert counts == expected
    assert sum(counts.values()) > 0


def test_a_student_still_applying_rides_nothing(client, office):
    before = get(client, office, "/trip-times")
    student = on_route()[0]
    student.stage = Stage.NEEDS_ROUTE  # taken off their route
    db.session.commit()
    after = get(client, office, "/trip-times")
    assert sum(t["studentCount"] for t in after["trips"]) < sum(
        t["studentCount"] for t in before["trips"]
    )


# ── Fleet ─────────────────────────────────────────────────────────────────


def test_each_bus_carries_the_students_on_its_route_and_stretch(client, office):
    answer = get(client, office, "/fleet")
    on_routes = route_buses(WEDNESDAY)
    expected = {}
    for student in on_route():
        for run in student.plan.runs:
            bus = bus_of(student, run, trips(), on_routes)
            trip = trip_for(trips(), run, student.grade)
            if bus and trip:
                expected.setdefault(bus, {}).setdefault(trip["id"], 0)
                expected[bus][trip["id"]] += 1
    for bus in answer["buses"]:
        mine = expected.get(bus["id"], {})
        assert bus["load"] == {t["id"]: mine.get(t["id"], 0) for t in trips()}
    assert any(any(bus["load"].values()) for bus in answer["buses"])


# ── Routes ────────────────────────────────────────────────────────────────


def test_routes_count_their_students_and_who_gets_on_at_each_stop(client, office):
    answer = get(client, office, "/routes")
    trip = current_trip(trips(), MOMENT)
    assert trip["run"] == "morning"
    for route in answer["routes"]:
        mine = [s for s in on_route() if route["id"] in (s.morning_route_id, s.evening_route_id)]
        assert route["studentCount"] == len(mine)
        assert route["load"] == {
            t["id"]: sum(rides(s, t) and getattr(s, f"{t['run']}_route_id") == route["id"]
                         for s in mine)
            for t in trips()
        }  # fmt: skip
        getting_on = {
            s.id: s.place(PlaceKind.PICKUP).stop_id
            for s in mine
            if s.morning_route_id == route["id"] and rides(s, trip)
        }
        shown = {r["id"]: stop["id"] for stop in route["stops"] for r in stop["riders"]}
        assert shown == {sid: stop for sid, stop in getting_on.items() if stop}
        assert route["stops"][-1]["riders"] == []  # the school
        # Every bus on the route carries its stretch; together, the whole trip.
        if route["buses"]:
            assert sum(b["students"] for b in route["buses"]) == route["load"][trip["id"]]
    assert any(r["studentCount"] for r in answer["routes"])


def test_a_student_whose_pin_lost_its_stop_counts_without_one(client, office):
    student = next(s for s in on_route() if s.morning_route_id)
    student.place(PlaceKind.PICKUP).stop_id = None
    db.session.commit()
    answer = get(client, office, "/routes")
    route = next(r for r in answer["routes"] if r["id"] == student.morning_route_id)
    assert route["withoutStop"] == 1
    assert all(r["withoutStop"] == 0 for r in answer["routes"] if r["id"] != route["id"])


# ── Schedule ──────────────────────────────────────────────────────────────


def test_the_schedule_gives_each_students_route_stretch_and_bus(client, office):
    answer = get(client, office, f"/schedule?weekOf={WEDNESDAY.isoformat()}")
    on_routes = route_buses(WEDNESDAY)
    sent = {s["id"]: s for s in answer["students"]}
    assert set(sent) == {s.id for s in on_route()}
    for student in on_route():
        entry = sent[student.id]
        for run, kind in (("morning", PlaceKind.PICKUP), ("evening", PlaceKind.DROPOFF)):
            route_id = getattr(student, f"{run}_route_id")
            assert entry[f"{run}RouteId"] == route_id
            assert entry[f"{run}BusId"] == bus_of(student, run, trips(), on_routes)
            if route_id is None:
                assert entry[f"{run}Stretch"] is None
            else:
                place = student.place(kind)
                stop = place.stop if place and place.stop_id else None
                assert entry[f"{run}Stretch"] == (stop.stretch if stop else 1)
