"""The route rules: the same cases as the front end's src/lib/route-fit.test.js
and the runStops cases in src/lib/shifts.test.js."""

import pytest

from app.fleet.route_rules import (
    free_bus_suggestion,
    route_fit,
    run_stops,
    seats_needed,
    times_trip,
)

senior_pickup = {"id": "am-senior", "run": "morning", "time": "06:00"}
junior_pickup = {"id": "am-junior", "run": "morning", "time": "08:00"}
junior_dropoff = {"id": "pm-junior", "run": "evening", "time": "14:00"}

# ── run_stops ─────────────────────────────────────────────────────────────

route = {
    "stops": [
        {"id": "depot", "time": "06:15"},
        {"id": "s1", "time": "06:24"},
        {"id": "school", "time": "07:41"},
    ]
}


def test_starts_a_pickup_at_the_trip_time_keeping_the_gaps():
    assert run_stops(route, junior_pickup) == [
        {"id": "depot", "time": "08:00"},
        {"id": "s1", "time": "08:09"},
        {"id": "school", "time": "09:26"},
    ]


def test_runs_a_drop_off_in_reverse_from_the_trip_time():
    assert run_stops(route, junior_dropoff) == [
        {"id": "school", "time": "14:00"},
        {"id": "s1", "time": "15:17"},
        {"id": "depot", "time": "15:26"},
    ]


def test_shows_this_shifts_pickup_else_the_first_pickup():
    trips = [senior_pickup, junior_pickup, junior_dropoff]
    assert times_trip(trips, junior_pickup) is junior_pickup
    assert times_trip(trips, junior_dropoff) is senior_pickup
    assert times_trip([junior_dropoff], junior_dropoff) is junior_dropoff
    assert times_trip([], None) is None


# ── seats_needed and route_fit ────────────────────────────────────────────


def test_seats_needed_is_the_busier_run():
    assert seats_needed({"morning": 30, "evening": 26}) == 30
    assert seats_needed({"morning": 0, "evening": 12}) == 12
    assert seats_needed({}) == 0


def fit(used, seats):
    return route_fit({"morning": used, "evening": 0}, seats)


def test_describes_how_full_the_bus_is():
    assert fit(34, 33)["status"] == "over"
    assert fit(30, 33)["status"] == "full"
    assert fit(25, 33)["status"] == "ok"
    assert fit(17, 40)["status"] == "roomy"
    assert fit(17, 40)["share"] == pytest.approx(0.425)


def test_treats_a_route_with_no_bus_or_no_students_separately():
    assert fit(12, None) == {"status": "no-bus", "used": 12, "share": None}
    assert fit(0, 33)["status"] == "ok"


# ── free_bus_suggestion ───────────────────────────────────────────────────

free = [
    {"id": "bus-08", "seats": 33},
    {"id": "bus-09", "seats": 52},
    {"id": "bus-10", "seats": 14},
]


def suggest(used, seats, bus_count=1):
    return free_bus_suggestion(fit(used, seats), seats, bus_count, free)


def test_adds_the_smallest_free_bus_that_seats_the_students_left_over():
    assert suggest(31, 33) == {"kind": "add", "bus": free[2]}
    assert suggest(50, 33) == {"kind": "add", "bus": free[0]}
    assert suggest(70, 33) == {"kind": "add", "bus": free[1]}


def test_offers_a_smaller_free_bus_to_a_roomy_route_with_one_bus():
    assert suggest(17, 40) == {"kind": "smaller", "bus": free[0]}
    assert suggest(12, 40) == {"kind": "smaller", "bus": free[2]}
    assert suggest(17, 40, 2) is None


def test_offers_a_free_bus_that_fits_to_a_route_with_no_bus():
    assert suggest(20, None, 0) == {"kind": "assign", "bus": free[0]}
    assert suggest(60, None, 0) is None


def test_suggests_nothing_when_the_route_fits_its_buses():
    assert suggest(25, 33) is None
