"""A driver's trip worked out from what is stored (app/trips/rules.py). The
trip_run cases are lib/trip-run.test.js's, so both sides agree."""

from datetime import date, datetime

from app.trips.rules import (
    ABSENT_THIS_MORNING,
    DIDNT_BOARD,
    absent_reason,
    boarding_check,
    dropoff_marks,
    ends_at,
    timed_stops,
    trip_run,
    trip_status,
    trip_stops,
    trip_students,
)

# ── lib/trip-run.test.js ──────────────────────────────────────────────────

STOPS = [{"id": "depot"}, {"id": "a"}, {"id": "b"}, {"id": "school"}]
RIDERS = [
    {"id": "r1", "morningStopId": "a", "eveningStopId": "a"},
    {"id": "r2", "morningStopId": "a", "eveningStopId": None},
    {"id": "r3", "morningStopId": "b", "eveningStopId": "b"},
]


def run(kind, marks=None, stops=STOPS):
    return trip_run(kind, stops, RIDERS, marks or {})


def test_starts_at_the_first_stop_with_students():
    found = run("morning")
    assert found["nextStop"]["id"] == "a"
    assert (found["riderCount"], found["onBoard"], found["stopsLeft"]) == (3, 0, 3)


def test_moves_on_once_every_student_at_a_stop_is_marked():
    found = run("morning", {"r1": {"mark": "picked-up"}, "r2": {"mark": "absent"}})
    assert found["stops"][1]["isDone"]
    assert found["nextStop"]["id"] == "b"
    assert found["onBoard"] == 1
    assert found["markedCount"] == 2
    assert not found["isEveryoneMarked"]


def test_heads_for_the_last_stop_when_everyone_is_marked():
    found = run("morning", {"r1": {"mark": "picked-up"}, "r2": {"mark": "picked-up"},
                            "r3": {"mark": "absent"}})  # fmt: skip
    assert found["nextStop"]["id"] == "school"
    assert (found["onBoard"], found["stopsLeft"]) == (2, 1)
    assert found["isEveryoneMarked"]


def test_counts_the_evening_run_from_the_students_who_rode():
    found = run("evening", {"r1": {"mark": "dropped-off"}}, list(reversed(STOPS)))
    # r2 isn't on the evening run; r1 is off; r3 is still on board.
    assert (found["riderCount"], found["onBoard"]) == (2, 1)
    assert found["nextStop"]["id"] == "b"


def test_a_trip_with_no_stops_but_the_school():
    found = trip_run("morning", [{"id": "school"}], [], {})
    assert found["nextStop"]["id"] == "school"
    assert (found["riderCount"], found["stopsLeft"]) == (0, 1)
    assert found["isEveryoneMarked"]


# ── Stops and times ───────────────────────────────────────────────────────

WEDNESDAY = date(2026, 12, 2)
SENIOR_AM = {"id": "senior-am", "name": "Senior pickup", "run": "morning", "time": "06:30",
             "firstGrade": "Grade 4", "lastGrade": "Grade 9"}  # fmt: skip
ALL_PM = {"id": "all-pm", "name": "Drop-off", "run": "evening", "time": "16:00",
          "firstGrade": "PP1", "lastGrade": "Grade 9"}  # fmt: skip
ROUTE = {
    "id": "route-kilimani",
    "stops": [
        {"id": "s1", "name": "Yaya", "position": [-1.29, 36.78], "time": "06:00", "stretch": 1},
        {"id": "s2", "name": "Valley", "position": [-1.30, 36.78], "time": "06:10", "stretch": 1},
        {"id": "s3", "name": "Lenana", "position": [-1.31, 36.78], "time": "06:20", "stretch": 2},
        {"id": "school", "name": "School", "position": [-1.32, 36.78], "time": "06:40"},
    ],
}


def seat(stop, stretch=1):
    return {"routeId": "route-kilimani", "stopId": stop, "stretch": stretch}


OTIENO = {"id": "otieno", "name": "Otieno", "grade": "Grade 6", "plan": "both",
          "morning": seat("s2"), "evening": seat("s2")}  # fmt: skip
NEEMA = {"id": "neema", "name": "Neema", "grade": "Grade 5", "plan": "both",
         "morning": seat("s3", 2), "evening": seat("s3", 2)}  # fmt: skip
JUNIOR = {"id": "amani", "name": "Amani", "grade": "Grade 2", "plan": "morning",
          "morning": seat("s1"), "evening": None}  # fmt: skip
PEOPLE = [OTIENO, NEEMA, JUNIOR]


def test_a_trip_calls_only_where_its_children_get_on_then_the_school():
    stops = trip_stops(ROUTE, SENIOR_AM, PEOPLE, stretch=1)
    # Amani rides the junior pickup; Neema is on stretch 2's bus.
    assert [(s["id"], s["time"]) for s in stops] == [("s2", "06:40"), ("school", "07:10")]
    evening = trip_stops(ROUTE, ALL_PM, PEOPLE, stretch=2)
    assert [(s["id"], s["time"]) for s in evening] == [("school", "16:00"), ("s3", "16:20")]


def test_times_run_from_the_trip_time_then_from_start():
    stops = trip_stops(ROUTE, SENIOR_AM, PEOPLE, stretch=1)
    planned = timed_stops(stops, WEDNESDAY)
    assert [s["arrivesAt"] for s in planned] == [
        "2026-12-02T06:40:00+03:00", "2026-12-02T07:10:00+03:00"]  # fmt: skip
    late = datetime.fromisoformat("2026-12-02T06:47:00+03:00")
    started = timed_stops(stops, WEDNESDAY, late)
    assert [s["arrivesAt"] for s in started] == [
        "2026-12-02T06:47:00+03:00", "2026-12-02T07:17:00+03:00"]  # fmt: skip
    assert ends_at(started) == "2026-12-02T07:17:00+03:00"
    assert timed_stops([], WEDNESDAY) == [] and ends_at([]) is None


def test_the_riders_of_a_trip_are_its_trip_time_route_and_stretch():
    assert [r["id"] for r in trip_students(PEOPLE, "route-kilimani", SENIOR_AM, 1)] == ["otieno"]
    assert [r["id"] for r in trip_students(PEOPLE, "route-kilimani", SENIOR_AM, 2)] == ["neema"]
    assert trip_students(PEOPLE, "route-ruaka", SENIOR_AM, 1) == []


def test_status():
    now = datetime.fromisoformat("2026-12-02T06:47:00+03:00")
    assert trip_status(None, None) == "ready"
    assert trip_status(now, None) == "active"
    assert trip_status(now, now) == "ended"


# ── Absences and the boarding check ───────────────────────────────────────

KEY = "2026-12-02-all-pm-bus-01"


def test_why_a_child_isnt_expected_on_a_drop_off():
    assert absent_reason(None, KEY) is None
    pickup = {"at": "pickup", "tripKey": "2026-12-02-senior-am-bus-01", "cleared": False}
    assert absent_reason(pickup, KEY) == ABSENT_THIS_MORNING
    assert absent_reason({**pickup, "cleared": True}, KEY) is None  # the office cleared it
    elsewhere = {"at": "boarding", "tripKey": "2026-12-02-all-pm-bus-02", "cleared": False}
    assert absent_reason(elsewhere, KEY) == DIDNT_BOARD
    # Missing at this trip's own check shows there as missing, not as a reason.
    assert absent_reason({**elsewhere, "tripKey": KEY}, KEY) is None


def person(id):
    return {"id": id, "name": id.title(), "grade": "Grade 6", "photoUrl": None,
            "guardian": {"name": "Jane", "phone": "+254700000000"},
            "morningStopId": "s2", "eveningStopId": "s2"}  # fmt: skip


def test_the_boarding_check_counts_the_children_expected():
    riders = [person("a"), person("b"), person("c")]
    reasons = {"c": ABSENT_THIS_MORNING}
    check = boarding_check(riders, reasons, {"a": {"mark": "boarded"}})
    assert (check["expected"], check["boarded"], check["missing"], check["absent"]) == (2, 1, 0, 1)
    assert not check["isComplete"]
    check = boarding_check(riders, reasons, {"a": {"mark": "boarded"}, "b": {"mark": "missing"},
                                             "c": {"mark": "boarded"}})  # fmt: skip
    assert check["isComplete"] and check["missing"] == 1
    assert check["riders"][2]["mark"] is None  # an absent child's mark is never shown


def test_absent_and_missing_children_are_marked_absent_on_the_drop_off():
    riders = [person("a"), person("b"), person("c")]
    marks = dropoff_marks(riders, {"c": ABSENT_THIS_MORNING}, {"b": {"mark": "missing"}},
                          {"a": {"mark": "dropped-off"}})  # fmt: skip
    assert marks == {
        "a": {"mark": "dropped-off"},
        "b": {"mark": "absent", "isLocked": True, "reason": DIDNT_BOARD},
        "c": {"mark": "absent", "isLocked": True, "reason": ABSENT_THIS_MORNING},
    }
