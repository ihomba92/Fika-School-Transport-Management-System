"""How a running bus is doing (app/trips/live.py)."""

from datetime import datetime, timedelta

from app.trips.live import (
    bus_status,
    delay_minutes,
    delayed,
    keep_position,
    last_passed_index,
    upcoming,
)
from app.trips.rules import trip_run

SIX = datetime.fromisoformat("2026-12-02T06:00:00+03:00")


def clock(minutes):
    return SIX + timedelta(minutes=minutes)


def at(minutes):
    return clock(minutes).isoformat()


# A pickup: Yaya (Amani, Baraka) 06:00, Valley (Chebet) 06:10, school 06:30.
PLANNED = [
    {"id": "yaya", "name": "Yaya", "arrivesAt": at(0)},
    {"id": "valley", "name": "Valley", "arrivesAt": at(10)},
    {"id": "school", "name": "School", "arrivesAt": at(30)},
]
RIDERS = [
    {"id": "amani", "name": "Amani", "morningStopId": "yaya", "eveningStopId": None},
    {"id": "baraka", "name": "Baraka", "morningStopId": "yaya", "eveningStopId": None},
    {"id": "chebet", "name": "Chebet", "morningStopId": "valley", "eveningStopId": None},
]


def run(marks):
    return trip_run("morning", PLANNED, RIDERS, marks)


def picked(minutes):
    return {"mark": "picked-up", "at": at(minutes)}


# ── Positions kept ────────────────────────────────────────────────────────


def test_a_position_is_kept_every_5_seconds_within_the_clock_window():
    now = clock(5)
    assert keep_position(now, None, now)
    assert keep_position(now, now - timedelta(seconds=5), now)
    assert not keep_position(now, now - timedelta(seconds=4), now)  # too soon
    assert not keep_position(now + timedelta(minutes=3), None, now)  # from the future
    assert not keep_position(now - timedelta(minutes=11), None, now)  # stale
    assert keep_position(now - timedelta(minutes=9), None, now)


# ── Delay ─────────────────────────────────────────────────────────────────


def test_a_bus_not_started_is_as_late_as_the_clock_past_the_trip_time():
    assert delay_minutes(PLANNED, run({}), None, clock(-10)) == 0  # early: never below 0
    assert delay_minutes(PLANNED, run({}), None, clock(7)) == 7


def test_before_any_stop_the_delay_is_the_late_start():
    assert delay_minutes(PLANNED, run({}), clock(4), clock(6)) == 4


def test_the_delay_is_how_late_the_last_passed_stop_was_passed():
    marks = {"amani": picked(3), "baraka": picked(6)}  # Yaya passed at 06:06
    assert last_passed_index(run(marks)) == 0
    assert delay_minutes(PLANNED, run(marks), clock(2), clock(9)) == 6
    marks["chebet"] = picked(12)  # Valley passed at 06:12: 2 minutes late
    assert last_passed_index(run(marks)) == 1
    assert delay_minutes(PLANNED, run(marks), clock(2), clock(13)) == 2


def test_an_absent_child_passes_the_stop_too():
    marks = {"amani": picked(1), "baraka": {"mark": "absent", "at": at(8)}}
    assert delay_minutes(PLANNED, run(marks), clock(0), clock(9)) == 8


# ── Status ────────────────────────────────────────────────────────────────


def test_status():
    now = clock(10)
    assert bus_status(None, None, None, 9, now) == "not-started"
    assert bus_status(clock(0), clock(30), None, 0, now) == "arrived"
    assert bus_status(clock(0), None, clock(9), 4, now) == "on-time"
    assert bus_status(clock(0), None, clock(9), 5, now) == "late"
    # No position for 2 minutes: from the last one, or from the start.
    assert bus_status(clock(0), None, clock(7), 0, now) == "signal-lost"
    assert bus_status(clock(9), None, None, 0, now) == "on-time"
    assert bus_status(clock(7), None, None, 0, now) == "signal-lost"


# ── Times and the next stops ──────────────────────────────────────────────


def test_later_stops_are_expected_as_late_as_the_bus():
    assert [s["arrivesAt"] for s in delayed(PLANNED, 6)] == [at(6), at(16), at(36)]


def test_the_next_stops_name_who_gets_on():
    marks = {"amani": picked(3), "baraka": picked(6)}
    found = upcoming(delayed(PLANNED, 6), run(marks))
    assert [(s["id"], s["riders"], s["arrivesAt"]) for s in found] == [
        ("valley", ["Chebet"], at(16)),
        ("school", [], at(36)),
    ]
