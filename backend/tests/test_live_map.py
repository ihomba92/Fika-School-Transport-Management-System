"""Positions, the live map and the dashboard (Module 6, Part 2) on the
sample school, Wednesday 2 Dec 2026, with Peter Otieno on Bus 03."""

from datetime import datetime, timedelta

import pytest
from test_driver_trips import (
    JUNIOR_PM,
    SENIOR_AM,
    board,
    call,
    mark,
    riders,
    start,
    trip,
)

from app.extensions import db
from app.models import TripPosition
from conftest import bearer, log_in

API = "/api/v1"


def send(client, peter, clock, position, seconds_ago=0, status=204):
    at = clock.at - timedelta(seconds=seconds_ago)
    return call(client, peter, "post", "/driver/positions", status,
                {"position": position, "accuracy": 9, "recordedAt": at.isoformat()},
                "/driver/positions")  # fmt: skip


def kept():
    return db.session.scalar(db.select(db.func.count()).select_from(TripPosition))


def live(client, office_headers):
    return call(client, office_headers, "get", "/admin/live", 200, contract="/admin/live")


def bus_03(answer):
    return next(b for b in answer["buses"] if b["bus"]["number"] == "Bus 03")


@pytest.mark.parametrize("path", ["/admin/live", "/admin/overview"])
def test_only_the_office_sees_the_live_map(client, accounts, path):
    assert client.get(f"{API}{path}").status_code == 401
    assert client.get(f"{API}{path}", headers=bearer(log_in(client))).status_code == 403


# ── Positions ─────────────────────────────────────────────────────────────


def test_positions_are_kept_only_while_a_trip_runs(client, peter, clock):
    send(client, peter, clock, [-1.29, 36.78])
    assert kept() == 0  # nothing running: answered, dropped
    start(client, peter, SENIOR_AM)
    send(client, peter, clock, [-1.29, 36.78])
    assert kept() == 1
    clock.at += timedelta(seconds=3)
    send(client, peter, clock, [-1.2901, 36.78])
    assert kept() == 1  # 3 seconds later: too soon
    clock.at += timedelta(seconds=12)
    send(client, peter, clock, [-1.2902, 36.78])
    send(client, peter, clock, [-1.2903, 36.78], seconds_ago=-300)  # 5 minutes ahead
    send(client, peter, clock, [-1.2904, 36.78], seconds_ago=900)  # 15 minutes old
    assert kept() == 2
    found = call(client, peter, "get", "/driver/trips/active", 200)
    assert found["busPosition"] == [-1.2902, 36.78]


def test_a_broken_position_is_refused(client, peter, clock):
    answer = send(client, peter, clock, [120, 36.78], status=422)
    assert answer["error"]["fields"]["position"] == "Send the position as [latitude, longitude]."


# ── The live map ──────────────────────────────────────────────────────────


def test_the_live_map_shows_the_shift_on_now(client, peter, clock, office_headers):
    clock.set("05:50")
    answer = live(client, office_headers)
    assert answer["trip"]["id"] == "trip-senior-pickup"
    assert {b["status"] for b in answer["buses"]} == {"not-started"}
    bus = bus_03(answer)
    assert bus["shiftId"] == SENIOR_AM and bus["bus"]["driver"]["name"] == "Peter Otieno"
    assert bus["stops"][-1]["id"] == "school" and bus["school"]["id"] == "school"
    assert bus["position"] == bus["nextStop"]["position"]  # the first stop, before any GPS
    assert bus["delayMinutes"] == 0 and bus["stopsPassed"] == 0


def test_a_bus_running_late(client, peter, clock, office_headers):
    # Its first stop is due at its map time; the bus leaves 3 minutes after.
    planned = datetime.fromisoformat(bus_03(live(client, office_headers))["stops"][0]["arrivesAt"])
    clock.at = planned + timedelta(minutes=3)
    start(client, peter, SENIOR_AM)
    send(client, peter, clock, [-1.29, 36.78])
    bus = bus_03(live(client, office_headers))
    assert (bus["status"], bus["delayMinutes"]) == ("on-time", 3)  # the late start
    # Everyone at the first stop marked 7 minutes after its map time.
    first_stop = trip(client, peter, SENIOR_AM)["stops"][0]
    clock.at = planned + timedelta(minutes=7)
    send(client, peter, clock, [-1.291, 36.78])
    for rider in first_stop["riders"]:
        mark(client, peter, SENIOR_AM, rider["id"], "picked-up")
    bus = bus_03(live(client, office_headers))
    assert (bus["status"], bus["delayMinutes"], bus["stopsPassed"]) == ("late", 7, 0)
    assert bus["stops"][0]["arrivesAt"] == (planned + timedelta(minutes=7)).isoformat()
    assert bus["isRunning"] and bus["lastSeenAt"] == clock.at.isoformat()
    assert bus["position"] == [-1.291, 36.78]
    assert bus["onBoard"] == len(first_stop["riders"])
    assert bus["upcoming"][0]["id"] == bus["nextStop"]["id"]
    assert bus["upcoming"][0]["riders"]  # the names getting on next


def test_no_position_for_2_minutes_is_signal_lost(client, peter, clock, office_headers):
    clock.set("06:00")
    start(client, peter, SENIOR_AM)
    clock.set("06:01")
    assert bus_03(live(client, office_headers))["status"] == "on-time"
    clock.set("06:03")
    assert bus_03(live(client, office_headers))["status"] == "signal-lost"
    send(client, peter, clock, [-1.29, 36.78])
    assert bus_03(live(client, office_headers))["status"] == "on-time"


def test_an_ended_trip_has_arrived(client, peter, clock, office_headers):
    clock.set("06:00")
    start(client, peter, SENIOR_AM)
    for child in riders(trip(client, peter, SENIOR_AM)):
        mark(client, peter, SENIOR_AM, child, "picked-up")
    clock.set("06:40")
    call(client, peter, "post", f"/driver/trips/{SENIOR_AM}/end", 204)
    bus = bus_03(live(client, office_headers))
    assert bus["status"] == "arrived" and bus["arrivedAt"] == "2026-12-02T06:40:00+03:00"
    assert bus["onBoard"] == 0 and bus["upcoming"] == [] and bus["nextStop"] is None
    assert bus["stopsPassed"] == bus["stopCount"]


# ── The dashboard ─────────────────────────────────────────────────────────


def test_the_dashboard_counts_the_buses_and_asks_about_a_missing_child(
    client, peter, clock, office_headers
):
    clock.set("14:00")
    first, *rest = riders(trip(client, peter, JUNIOR_PM))
    board(client, peter, JUNIOR_PM, first, "missing")
    for child in rest:
        board(client, peter, JUNIOR_PM, child, "boarded")
    start(client, peter, JUNIOR_PM)
    send(client, peter, clock, [-1.29, 36.78])
    found = call(client, office_headers, "get", "/admin/overview", 200, contract="/admin/overview")
    assert found["trip"]["id"] == "trip-junior-dropoff"
    assert found["term"]["name"] == "Term 1 · 2027"  # the next term, in the holiday
    stats = found["stats"]
    assert stats["busesRunning"] == 1 and stats["busCount"] == 8
    assert stats["riding"] == sum(b["riderCount"] for b in found["buses"])
    boarding = [a for a in found["attention"] if a["kind"] == "boarding"]
    assert len(boarding) == 1 and "didn't board Bus 03 at school" in boarding[0]["title"]
    assert boarding[0]["action"]["href"].startswith("tel:+254")
    # The office marks the child present: nothing left to look at for them.
    call(client, office_headers, "post", f"/admin/students/{first}/present", 200)
    found = call(client, office_headers, "get", "/admin/overview", 200)
    assert [a for a in found["attention"] if a["kind"] == "boarding"] == []
