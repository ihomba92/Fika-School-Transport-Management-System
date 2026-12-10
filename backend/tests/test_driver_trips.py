"""The driver's day (Module 6, Part 1) on the sample school, Wednesday
2 Dec 2026. Peter Otieno drives Bus 03 on the Kilimani route: the senior
pickup at 06:00, the junior pickup at 08:00, the junior drop-off at 14:00
and the senior drop-off at 15:45."""

from datetime import datetime, timedelta

import pytest

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.models import Absence, Shift, Trip, TripMark, User
from app.students import admin_students
from app.trips import driver as driver_routes
from app.trips import office
from conftest import bearer, log_in
from contract import assert_matches_contract

API = "/api/v1"
SENIOR_AM = "2026-12-02-trip-senior-pickup-bus-03"
JUNIOR_AM = "2026-12-02-trip-junior-pickup-bus-03"
JUNIOR_PM = "2026-12-02-trip-junior-dropoff-bus-03"


class Clock:
    def __init__(self):
        self.at = datetime.fromisoformat("2026-12-02T06:00:00+03:00")

    def __call__(self):
        return self.at

    def set(self, clock):
        hour, minute = map(int, clock.split(":"))
        self.at = self.at.replace(hour=hour, minute=minute)


@pytest.fixture
def clock(monkeypatch):
    found = Clock()
    monkeypatch.setattr(driver_routes, "now", found)
    monkeypatch.setattr(office, "now", found)
    monkeypatch.setattr(admin_students, "now", found)
    return found


@pytest.fixture
def peter(client, accounts, trip_times, clock):
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(clock.at.date())
    return bearer(log_in(client, "driver@example.com"))


@pytest.fixture
def office_headers(client, peter):
    return bearer(log_in(client, "admin@example.com"))


def call(client, headers, method, path, status, body=None, contract=None):
    response = getattr(client, method)(f"{API}{path}", headers=headers, json=body)
    assert response.status_code == status, response.get_json()
    if contract:
        assert_matches_contract(response, contract, method)
    return response.get_json()


def day(client, peter):
    return call(client, peter, "get", "/driver/day", 200, contract="/driver/day")


def trip(client, peter, key):
    return next(t for t in day(client, peter)["trips"] if t["id"] == key)


def start(client, peter, key, status=204):
    return call(client, peter, "post", f"/driver/trips/{key}/start", status,
                contract="/driver/trips/{tripId}/start")  # fmt: skip


def mark(client, peter, key, rider, value, status=204):
    return call(client, peter, "put", f"/driver/trips/{key}/marks/{rider}", status,
                {"mark": value}, "/driver/trips/{tripId}/marks/{riderId}")  # fmt: skip


def board(client, peter, key, rider, value, status=204):
    return call(client, peter, "put", f"/driver/trips/{key}/boarding/{rider}", status,
                {"mark": value}, "/driver/trips/{tripId}/boarding/{riderId}")  # fmt: skip


def riders(found):
    return [r["id"] for stop in found["stops"] for r in stop["riders"]]


def code(answer):
    return answer["error"]["code"]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/driver/day"),
        ("get", "/driver/trips/active"),
        ("post", f"/driver/trips/{SENIOR_AM}/start"),
        ("get", "/driver/profile"),
    ],
)
def test_only_drivers_have_a_day(client, accounts, method, path):
    assert getattr(client, method)(f"{API}{path}").status_code == 401
    parent = bearer(log_in(client))
    assert getattr(client, method)(f"{API}{path}", headers=parent).status_code == 403


# ── The day ───────────────────────────────────────────────────────────────


def test_the_day_lists_peters_four_trips_in_time_order(client, peter):
    found = day(client, peter)
    assert found["bus"]["number"] == "Bus 03" and found["bus"]["route"] == "Kilimani route"
    assert [t["id"] for t in found["trips"]] == [
        SENIOR_AM, JUNIOR_AM, JUNIOR_PM, "2026-12-02-trip-senior-dropoff-bus-03"]  # fmt: skip
    assert {t["status"] for t in found["trips"]} == {"ready"}
    assert found["activeTripId"] is None
    senior = found["trips"][0]
    assert senior["startsAt"] == "2026-12-02T06:00:00+03:00"
    assert senior["stops"][-1]["id"] == "school" and senior["boarding"] is None
    assert senior["riderCount"] == len(riders(senior)) == 9
    # A drop-off starts at school, with the boarding check.
    junior_pm = found["trips"][2]
    assert junior_pm["stops"][0]["id"] == "school"
    assert junior_pm["boarding"]["expected"] == junior_pm["riderCount"]


def test_nothing_runs_until_the_driver_starts(client, peter):
    assert client.get(f"{API}/driver/trips/active", headers=peter).status_code == 204


# ── Start, marks and end on a pickup ──────────────────────────────────────


def test_a_pickup_from_start_to_end(client, peter, clock):
    clock.set("06:07")
    start(client, peter, SENIOR_AM)
    start(client, peter, SENIOR_AM)  # pressed twice: still one trip
    found = call(client, peter, "get", "/driver/trips/active", 200,
                 contract="/driver/trips/active")  # fmt: skip
    assert found["id"] == SENIOR_AM and found["status"] == "active"
    assert found["startedAt"] == "2026-12-02T06:07:00+03:00"
    # Times move with the start: the first stop is due when the bus leaves.
    assert found["stops"][0]["arrivesAt"] == "2026-12-02T06:07:00+03:00"
    assert found["busPosition"] == found["stops"][0]["position"]
    assert day(client, peter)["activeTripId"] == SENIOR_AM

    children = riders(found)
    first, *rest = children
    mark(client, peter, SENIOR_AM, first, "picked-up")
    found = trip(client, peter, SENIOR_AM)
    assert (found["onBoard"], found["markedCount"]) == (1, 1)
    answer = call(client, peter, "post", f"/driver/trips/{SENIOR_AM}/end", 409,
                  contract="/driver/trips/{tripId}/end")  # fmt: skip
    assert code(answer) == "NOT_ALL_MARKED"
    for child in rest:
        mark(client, peter, SENIOR_AM, child, "picked-up")
    clock.set("07:20")
    call(client, peter, "post", f"/driver/trips/{SENIOR_AM}/end", 204)
    assert trip(client, peter, SENIOR_AM)["status"] == "ended"
    assert client.get(f"{API}/driver/trips/active", headers=peter).status_code == 204
    assert code(mark(client, peter, SENIOR_AM, first, "absent", 409)) == "TRIP_ENDED"
    assert code(start(client, peter, SENIOR_AM, 409)) == "TRIP_ENDED"
    assert code(call(client, peter, "post", f"/driver/trips/{SENIOR_AM}/end", 409)) == "TRIP_ENDED"


def test_one_trip_at_a_time_and_only_today(client, peter):
    start(client, peter, SENIOR_AM)
    assert code(start(client, peter, JUNIOR_AM, 409)) == "TRIP_RUNNING"
    tomorrow = "2026-12-03-trip-senior-pickup-bus-03"
    assert code(start(client, peter, tomorrow, 409)) == "NOT_TODAY"


def test_another_drivers_trip_is_not_found(client, peter):
    other = db.session.scalars(
        db.select(Shift).where(Shift.date == Shift.date, Shift.route_id.is_not(None))
    ).all()
    peter_id = db.session.scalar(db.select(User.id).where(User.email == "driver@example.com"))
    row = next(r for r in other if r.driver_id and r.driver_id != peter_id)
    answer = start(client, peter, row.to_dict()["id"], 404)
    assert answer["error"]["message"] == "We could not find that trip."
    assert code(start(client, peter, "nothing", 404)) == "NOT_FOUND"


def test_marks_need_a_started_trip_and_a_child_on_it(client, peter):
    child = riders(trip(client, peter, SENIOR_AM))[0]
    assert code(mark(client, peter, SENIOR_AM, child, "picked-up", 409)) == "TRIP_NOT_STARTED"
    start(client, peter, SENIOR_AM)
    assert code(mark(client, peter, SENIOR_AM, "nobody", "picked-up", 409)) == "NOT_ON_TRIP"
    answer = mark(client, peter, SENIOR_AM, child, "dropped-off", 422)
    assert answer["error"]["fields"]["mark"] == "This is a pickup: mark picked up or absent."
    answer = mark(client, peter, SENIOR_AM, child, "late", 422)
    assert answer["error"]["fields"]["mark"] == "Choose picked up, dropped off or absent."


def test_absent_at_pickup_is_absent_for_the_day_until_undone(client, peter):
    start(client, peter, SENIOR_AM)
    child = riders(trip(client, peter, SENIOR_AM))[0]
    mark(client, peter, SENIOR_AM, child, "absent")
    absence = db.session.scalar(db.select(Absence))
    assert (absence.student_id, absence.at.value) == (child, "pickup")
    mark(client, peter, SENIOR_AM, child, "picked-up")  # changed their mind
    assert db.session.scalar(db.select(Absence)) is None
    mark(client, peter, SENIOR_AM, child, "absent")
    call(client, peter, "delete", f"/driver/trips/{SENIOR_AM}/marks/{child}", 204)
    assert db.session.scalar(db.select(Absence)) is None
    assert db.session.scalar(db.select(TripMark)) is None


# ── The office's Mark present ─────────────────────────────────────────────


def test_the_office_marks_an_absent_child_present(client, peter, office_headers):
    start(client, peter, SENIOR_AM)
    child = riders(trip(client, peter, SENIOR_AM))[0]
    mark(client, peter, SENIOR_AM, child, "absent")
    page = call(client, office_headers, "get", f"/admin/students/{child}", 200,
                contract="/admin/students/{studentId}")  # fmt: skip
    absence = page["today"]["absence"]
    assert (absence["at"], absence["tripId"], absence["busNumber"]) == (
        "pickup", SENIOR_AM, "Bus 03")  # fmt: skip
    today = call(client, office_headers, "post", f"/admin/students/{child}/present", 200,
                 contract="/admin/students/{studentId}/present")  # fmt: skip
    assert today["absence"]["clearedAt"] == "2026-12-02T06:00:00+03:00"
    answer = call(client, office_headers, "post", f"/admin/students/{child}/present", 409)
    assert code(answer) == "NOT_ABSENT"
    assert answer["error"]["message"].endswith("isn't marked absent today.")


# ── The boarding check and a drop-off ─────────────────────────────────────


def test_a_drop_off_checks_boarding_before_it_leaves(client, peter, clock):
    clock.set("14:00")
    found = trip(client, peter, JUNIOR_PM)
    first, second, *rest = riders(found)
    assert code(start(client, peter, JUNIOR_PM, 409)) == "BOARDING_INCOMPLETE"
    assert code(board(client, peter, JUNIOR_AM, first, "boarded", 409)) == "NOT_A_DROPOFF"
    board(client, peter, JUNIOR_PM, first, "missing")
    for child in [second, *rest]:
        board(client, peter, JUNIOR_PM, child, "boarded")
    check = trip(client, peter, JUNIOR_PM)["boarding"]
    assert (check["boarded"], check["missing"], check["isComplete"]) == (len(rest) + 1, 1, True)
    assert db.session.scalar(db.select(Absence)).at.value == "boarding"

    start(client, peter, JUNIOR_PM)
    assert code(board(client, peter, JUNIOR_PM, first, "boarded", 409)) == "TRIP_LEFT"
    # The child missing at boarding is marked absent already, and locked.
    running = trip(client, peter, JUNIOR_PM)
    locked = next(r for s in running["stops"] for r in s["riders"] if r["id"] == first)
    assert locked["mark"] == {"mark": "absent", "isLocked": True,
                              "reason": "Didn’t board at school"}  # fmt: skip
    assert code(mark(client, peter, JUNIOR_PM, first, "dropped-off", 409)) == "NO_ABSENT_ON_DROPOFF"
    assert code(mark(client, peter, JUNIOR_PM, second, "absent", 409)) == "NO_ABSENT_ON_DROPOFF"
    for child in [second, *rest]:
        mark(client, peter, JUNIOR_PM, child, "dropped-off")
    assert trip(client, peter, JUNIOR_PM)["isEveryoneMarked"]
    call(client, peter, "post", f"/driver/trips/{JUNIOR_PM}/end", 204)


def test_a_child_absent_this_morning_is_not_expected_on_the_drop_off(
    client, peter, clock, office_headers
):
    clock.set("08:00")
    start(client, peter, JUNIOR_AM)
    child = next(c for c in riders(trip(client, peter, JUNIOR_AM))
                 if c in riders(trip(client, peter, JUNIOR_PM)))  # fmt: skip
    mark(client, peter, JUNIOR_AM, child, "absent")
    clock.set("14:00")
    check = trip(client, peter, JUNIOR_PM)["boarding"]
    row = next(r for r in check["riders"] if r["id"] == child)
    assert row["absentReason"] == "Absent this morning" and check["absent"] == 1
    # The office hears they came later: expected again.
    call(client, office_headers, "post", f"/admin/students/{child}/present", 200)
    check = trip(client, peter, JUNIOR_PM)["boarding"]
    assert check["absent"] == 0


# ── The profile ───────────────────────────────────────────────────────────


def test_a_driver_sees_their_profile_and_changes_only_their_phone(client, peter):
    found = call(client, peter, "get", "/driver/profile", 200, contract="/driver/profile")
    assert found["driver"]["name"] == "Peter Otieno" and "email" not in found["driver"]
    assert found["bus"]["number"] == "Bus 03"
    changed = call(client, peter, "patch", "/driver/profile", 200, {"phone": "0722 000 111"},
                   "/driver/profile")  # fmt: skip
    assert changed["phone"] == "+254722000111" and changed["name"] == "Peter Otieno"
    answer = call(client, peter, "patch", "/driver/profile", 422, {"phone": "12"})
    assert "phone" in answer["error"]["fields"]


def test_a_started_trip_keeps_what_ran(client, peter):
    start(client, peter, SENIOR_AM)
    record = db.session.scalar(db.select(Trip))
    assert record.route_id == "route-kilimani" and record.started_at is not None
    assert record.started_at - datetime.fromisoformat("2026-12-02T06:00:00+03:00") == timedelta(0)


# ── The Students page shows today's marks (asked for on 10 Dec 2026) ──────


def listed(client, office_headers, student_id):
    found = call(client, office_headers, "get", "/admin/students?route=route-kilimani&perPage=200",
                 200, contract="/admin/students")  # fmt: skip
    return next(s for s in found["students"] if s["id"] == student_id)["today"]


def test_the_students_page_follows_a_child_through_the_day(client, peter, clock, office_headers):
    child = next(c for c in riders(trip(client, peter, JUNIOR_AM))
                 if c in riders(trip(client, peter, JUNIOR_PM)))  # fmt: skip
    assert listed(client, office_headers, child) == {
        "morning": {"mark": "waiting", "at": None},
        "evening": {"mark": "waiting", "at": None},
    }
    clock.set("08:05")
    start(client, peter, JUNIOR_AM)
    mark(client, peter, JUNIOR_AM, child, "picked-up")
    today = listed(client, office_headers, child)
    assert today["morning"] == {"mark": "picked-up", "at": "2026-12-02T08:05:00+03:00"}
    for other in riders(trip(client, peter, JUNIOR_AM)):
        if other != child:
            mark(client, peter, JUNIOR_AM, other, "picked-up")
    call(client, peter, "post", f"/driver/trips/{JUNIOR_AM}/end", 204)
    clock.set("14:00")
    board(client, peter, JUNIOR_PM, child, "boarded")
    assert listed(client, office_headers, child)["evening"]["mark"] == "boarded"
    for other in riders(trip(client, peter, JUNIOR_PM)):
        if other != child:
            board(client, peter, JUNIOR_PM, other, "boarded")
    start(client, peter, JUNIOR_PM)
    clock.set("14:20")
    mark(client, peter, JUNIOR_PM, child, "dropped-off")
    assert listed(client, office_headers, child)["evening"] == {
        "mark": "dropped-off", "at": "2026-12-02T14:20:00+03:00"}  # fmt: skip


def test_absent_this_morning_shows_absent_for_the_ride_home(client, peter, clock, office_headers):
    clock.set("08:00")
    start(client, peter, JUNIOR_AM)
    child = riders(trip(client, peter, JUNIOR_AM))[0]
    mark(client, peter, JUNIOR_AM, child, "absent")
    today = listed(client, office_headers, child)
    assert today["morning"]["mark"] == "absent"
    if today["evening"] is not None:
        assert today["evening"]["mark"] == "absent"
        call(client, office_headers, "post", f"/admin/students/{child}/present", 200)
        assert listed(client, office_headers, child)["evening"]["mark"] == "waiting"
