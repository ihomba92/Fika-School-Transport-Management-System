"""The trip time rules: the same cases as the front end's src/lib/trip-times.test.js."""

from datetime import datetime

from app.fleet.trip_times import (
    check_trip_times,
    covers_grade,
    current_trip,
    grade_range,
    sort_trips,
    trip_for,
)


def trip(id, run, time, first_grade, last_grade):
    return {
        "id": id,
        "name": id,
        "run": run,
        "time": time,
        "firstGrade": first_grade,
        "lastGrade": last_grade,
    }


senior_pickup = trip("Senior pickup", "morning", "06:00", "Grade 4", "Grade 9")
junior_pickup = trip("Junior pickup", "morning", "08:00", "PP1", "Grade 3")
junior_dropoff = trip("Junior drop-off", "evening", "14:00", "PP1", "Grade 3")
senior_dropoff = trip("Senior drop-off", "evening", "15:45", "Grade 4", "Grade 9")
trips = [senior_dropoff, junior_pickup, junior_dropoff, senior_pickup]


# ── grades ────────────────────────────────────────────────────────────────


def test_knows_which_grades_a_trip_covers():
    assert covers_grade(junior_pickup, "PP2")
    assert not covers_grade(junior_pickup, "Grade 4")
    assert not covers_grade(junior_pickup, "Form 1")


def test_finds_the_trip_a_child_rides_on_each_run():
    assert trip_for(trips, "morning", "Grade 2") is junior_pickup
    assert trip_for(trips, "evening", "Grade 7") is senior_dropoff
    assert trip_for([senior_pickup], "morning", "PP1") is None


def test_names_the_grades():
    assert grade_range(junior_pickup) == "PP1 – Grade 3"
    assert grade_range(trip("x", "morning", "07:00", "PP1", "Grade 9")) == "All grades"
    assert grade_range(trip("x", "morning", "07:00", "PP2", "PP2")) == "PP2"


# ── sort_trips ────────────────────────────────────────────────────────────


def test_lists_pickups_first_each_run_by_time():
    assert [t["id"] for t in sort_trips(trips)] == [
        "Senior pickup",
        "Junior pickup",
        "Junior drop-off",
        "Senior drop-off",
    ]


# ── current_trip ──────────────────────────────────────────────────────────


def at(clock):
    return datetime.fromisoformat(f"2026-10-13T{clock}:00+03:00")


def test_is_the_trip_on_now_else_the_next_one_else_the_last():
    assert current_trip(trips, at("05:00"))["id"] == "Senior pickup"
    assert current_trip(trips, at("06:52"))["id"] == "Senior pickup"
    assert current_trip(trips, at("08:30"))["id"] == "Junior pickup"
    # Two hours after a start, the next trip is shown.
    assert current_trip(trips, at("10:30"))["id"] == "Junior drop-off"
    assert current_trip(trips, at("21:00"))["id"] == "Senior drop-off"
    assert current_trip([], at("06:00")) is None


def test_reads_the_time_in_nairobi_whatever_the_servers_timezone():
    # 03:52 UTC is 06:52 in Nairobi.
    utc = datetime.fromisoformat("2026-10-13T03:52:00+00:00")
    assert current_trip(trips, utc)["id"] == "Senior pickup"


# ── check_trip_times ──────────────────────────────────────────────────────


def test_accepts_trips_that_cover_every_grade_once_per_run():
    assert check_trip_times(trips) == {"errors": {}, "notes": []}


def test_refuses_two_pickups_for_the_same_grade():
    clash = trip("Early pickup", "morning", "05:45", "Grade 3", "Grade 4")
    result = check_trip_times([*trips, clash])
    assert result["errors"] == {
        "Early pickup": (
            "Shares grades with Junior pickup. Each grade can have only one pickup time."
        )
    }


def test_notes_grades_with_no_pickup_or_drop_off():
    result = check_trip_times([senior_pickup, junior_dropoff])
    assert result["notes"] == [
        "No pickup time for PP1, PP2, Grade 1, Grade 2 and Grade 3.",
        "No drop-off time for Grade 4, Grade 5, Grade 6, Grade 7, Grade 8 and Grade 9.",
    ]
