"""What a parent sees of a trip (app/trips/parents.py)."""

from datetime import datetime, timedelta

from app.trips.parents import minutes_until, pick_trip, progress_of, ride_kind, summarize

SIX = datetime.fromisoformat("2026-12-02T06:00:00+03:00")


def at(minutes):
    return (SIX + timedelta(minutes=minutes)).isoformat()


PICKUP = [
    {"id": "a", "name": "A", "arrivesAt": at(0)},
    {"id": "b", "name": "B", "arrivesAt": at(10)},
    {"id": "c", "name": "C", "arrivesAt": at(20)},
    {"id": "school", "name": "School", "arrivesAt": at(30)},
]
DROPOFF = [
    {"id": "school", "name": "School", "arrivesAt": at(600)},
    {"id": "c", "name": "C", "arrivesAt": at(610)},
    {"id": "b", "name": "B", "arrivesAt": at(620)},
]


def progress(status, passed=-1):
    return {"status": status, "position": [0, 0], "lastPassedIndex": passed}


def test_the_trip_on_the_way_then_the_next_then_the_last():
    morning = {"id": "am", "status": "finished", "startsAt": at(0)}
    evening = {"id": "pm", "status": "not-started", "startsAt": at(600)}
    assert pick_trip([morning, evening])["id"] == "pm"
    assert pick_trip([morning, {**evening, "status": "on-the-way"}])["id"] == "pm"
    assert pick_trip([morning, {**evening, "status": "finished"}])["id"] == "pm"
    assert pick_trip([{**morning, "status": "not-started"}, evening])["id"] == "am"
    assert pick_trip([]) is None


def test_progress_from_the_live_bus():
    assert progress_of("not-started", 0, 3, [1, 2])["lastPassedIndex"] == -1
    assert progress_of("late", 1, 3, [1, 2]) == {
        "status": "on-the-way", "position": [1, 2], "lastPassedIndex": 1}  # fmt: skip
    assert progress_of("arrived", 1, 3, [1, 2])["status"] == "finished"


def test_a_pickup_coming_then_to_school_then_at_school():
    now = SIX + timedelta(minutes=4)
    assert summarize("morning", PICKUP, progress("not-started"), "b", now)["phase"] == "not-started"
    coming = summarize("morning", PICKUP, progress("on-the-way", 0), "b", now)
    assert (coming["phase"], coming["minutesAway"], coming["stopsAway"]) == ("coming", 6, 1)
    assert coming["nextStop"]["id"] == "b" and coming["school"]["id"] == "school"
    to_school = summarize("morning", PICKUP, progress("on-the-way", 1), "b", now)
    assert (to_school["phase"], to_school["minutesAway"]) == ("to-school", 26)
    assert summarize("morning", PICKUP, progress("finished", 3), "b", now)["phase"] == "at-school"


def test_a_drop_off_going_home_then_home():
    now = SIX + timedelta(minutes=605)
    assert (
        summarize("evening", DROPOFF, progress("not-started"), "b", now)["phase"] == "not-started"
    )
    going = summarize("evening", DROPOFF, progress("on-the-way", 0), "b", now)
    assert (going["phase"], going["minutesAway"], going["stopsAway"]) == ("going-home", 15, 2)
    assert going["school"]["id"] == "school" and going["nextStop"]["id"] == "c"
    assert summarize("evening", DROPOFF, progress("on-the-way", 2), "b", now)["phase"] == "home"
    assert summarize("evening", DROPOFF, progress("finished", 2), "b", now)["phase"] == "home"


def test_minutes_until_rounds_up_and_never_goes_below_zero():
    assert minutes_until(at(10), SIX + timedelta(seconds=30)) == 10
    assert minutes_until(at(0), SIX + timedelta(minutes=5)) == 0


def test_where_a_child_is_on_the_trip_on_now():
    assert ride_kind("morning", "not-started", None) == "not-started"
    assert ride_kind("morning", "on-time", None) == "waiting"
    assert ride_kind("morning", "late", "picked-up") == "on-bus"
    assert ride_kind("morning", "arrived", "picked-up") == "at-school"
    assert ride_kind("evening", "on-time", None) == "on-bus"
    assert ride_kind("evening", "on-time", "dropped-off") == "dropped-off"
