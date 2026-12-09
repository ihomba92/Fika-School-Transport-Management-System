"""Who rides which trip, route, stretch and stop (app/fleet/riders.py)."""

from app.fleet.riders import (
    bus_loads,
    load_of,
    route_load,
    run_stops_used,
    seat_on,
    stop_riders,
    trip_counts,
    trip_riders,
    with_riders,
)

JUNIOR_AM = {"id": "junior-am", "run": "morning", "time": "06:00",
             "firstGrade": "PP1", "lastGrade": "Grade 3"}  # fmt: skip
SENIOR_AM = {"id": "senior-am", "run": "morning", "time": "06:30",
             "firstGrade": "Grade 4", "lastGrade": "Grade 9"}  # fmt: skip
ALL_PM = {"id": "all-pm", "run": "evening", "time": "16:00",
          "firstGrade": "PP1", "lastGrade": "Grade 9"}  # fmt: skip
TRIPS = [JUNIOR_AM, SENIOR_AM, ALL_PM]


def seat(route="route-kilimani", stop="stop-a", stretch=1):
    return {"routeId": route, "stopId": stop, "stretch": stretch}


def rider(id, grade="Grade 2", plan="both", morning=None, evening=None, name=None):
    return {"id": id, "name": name or id.title(), "grade": grade, "plan": plan,
            "morning": morning, "evening": evening}  # fmt: skip


WANJIKU = rider("wanjiku", "Grade 2", morning=seat(stop="stop-a"), evening=seat(stop="stop-a"))
OTIENO = rider("otieno", "Grade 6", morning=seat(stop="stop-b", stretch=2),
               evening=seat(stop="stop-b", stretch=2))  # fmt: skip
AKINYI = rider("akinyi", "Grade 1", plan="evening", evening=seat(stop="stop-c", stretch=2))
BARAKA = rider("baraka", "Grade 3", morning=seat(route="route-ruaka", stop="stop-r"),
               evening=seat(route="route-ruaka", stop="stop-r"))  # fmt: skip
RIDERS = [WANJIKU, OTIENO, AKINYI, BARAKA]


# ── seat_on, trip_riders ──────────────────────────────────────────────────


def test_a_rider_rides_the_trip_time_of_their_grade():
    assert seat_on(WANJIKU, JUNIOR_AM)["stopId"] == "stop-a"
    assert seat_on(WANJIKU, SENIOR_AM) is None
    assert seat_on(OTIENO, SENIOR_AM)["stretch"] == 2


def test_a_run_outside_the_plan_has_no_seat():
    # Even if a route were left behind on the run the plan dropped.
    leftover = rider("leftover", plan="evening", morning=seat(), evening=seat())
    assert seat_on(leftover, JUNIOR_AM) is None
    assert seat_on(leftover, ALL_PM) is not None


def test_a_run_without_a_route_has_no_seat():
    assert seat_on(rider("x", morning=None), JUNIOR_AM) is None
    assert seat_on(rider("x", morning={"routeId": None, "stopId": None, "stretch": 1}),
                   JUNIOR_AM) is None  # fmt: skip


def test_a_grade_no_trip_covers_rides_nothing():
    stray = rider("stray", grade="Grade 12", morning=seat(), evening=seat())
    assert trip_counts([stray], TRIPS) == {"junior-am": 0, "senior-am": 0, "all-pm": 0}


def test_trip_riders_keeps_each_seat():
    assert [(r["id"], s["stopId"]) for r, s in trip_riders(RIDERS, ALL_PM)] == [
        ("wanjiku", "stop-a"), ("otieno", "stop-b"), ("akinyi", "stop-c"), ("baraka", "stop-r")
    ]  # fmt: skip


# ── Counts ────────────────────────────────────────────────────────────────


def test_trip_counts():
    assert trip_counts(RIDERS, TRIPS) == {"junior-am": 2, "senior-am": 1, "all-pm": 4}
    assert trip_counts([], TRIPS) == {"junior-am": 0, "senior-am": 0, "all-pm": 0}


def test_route_load_counts_the_whole_route_or_one_stretch():
    assert route_load(RIDERS, "route-kilimani", TRIPS) == {
        "junior-am": 1, "senior-am": 1, "all-pm": 3}  # fmt: skip
    assert route_load(RIDERS, "route-kilimani", TRIPS, stretch=2) == {
        "junior-am": 0, "senior-am": 1, "all-pm": 2}  # fmt: skip
    assert route_load(RIDERS, "route-nowhere", TRIPS) == {
        "junior-am": 0, "senior-am": 0, "all-pm": 0}  # fmt: skip


def test_bus_loads_follow_the_bus_on_each_route_and_stretch():
    on_routes = {
        ("route-kilimani", 1, "junior-am"): "bus-01",
        ("route-kilimani", 2, "senior-am"): "bus-02",
        ("route-kilimani", 1, "all-pm"): "bus-01",
        ("route-kilimani", 2, "all-pm"): "bus-02",
        ("route-ruaka", 1, "junior-am"): "bus-03",
        # Ruaka has no bus on the evening: Baraka counts on nobody.
    }
    loads = bus_loads(RIDERS, TRIPS, on_routes)
    assert loads == {
        "bus-01": {"junior-am": 1, "all-pm": 1},
        "bus-02": {"senior-am": 1, "all-pm": 2},
        "bus-03": {"junior-am": 1},
    }
    assert load_of(loads, "bus-02", TRIPS) == {"junior-am": 0, "senior-am": 1, "all-pm": 2}
    assert load_of(loads, "bus-09", TRIPS) == {"junior-am": 0, "senior-am": 0, "all-pm": 0}


def test_one_bus_on_two_trip_times_counts_each_on_its_own():
    on_routes = {("route-kilimani", s, t["id"]): "bus-01" for s in (1, 2) for t in TRIPS}
    assert bus_loads(RIDERS, TRIPS, on_routes)["bus-01"] == {
        "junior-am": 1, "senior-am": 1, "all-pm": 3}  # fmt: skip


# ── Stops ─────────────────────────────────────────────────────────────────


def test_stop_riders_by_name_and_without_a_stop():
    waiting = rider("zawadi", evening=seat(stop=None), name="Zawadi")
    two = rider("abdi", "Grade 7", evening=seat(stop="stop-b", stretch=2), name="abdi")
    at_stop, without = stop_riders([*RIDERS, waiting, two], "route-kilimani", ALL_PM)
    assert at_stop == {
        "stop-a": [{"id": "wanjiku", "name": "Wanjiku", "grade": "Grade 2"}],
        # By name, whatever the capitals.
        "stop-b": [
            {"id": "abdi", "name": "abdi", "grade": "Grade 7"},
            {"id": "otieno", "name": "Otieno", "grade": "Grade 6"},
        ],
        "stop-c": [{"id": "akinyi", "name": "Akinyi", "grade": "Grade 1"}],
    }
    assert without == 1


def test_stop_riders_only_on_that_trip_time():
    at_stop, without = stop_riders(RIDERS, "route-kilimani", JUNIOR_AM)
    assert at_stop == {"stop-a": [{"id": "wanjiku", "name": "Wanjiku", "grade": "Grade 2"}]}
    assert without == 0


def test_with_riders_gives_every_stop_a_list():
    stops = [{"id": "stop-a"}, {"id": "stop-b"}, {"id": "school"}]
    assert with_riders(stops, {"stop-b": [{"id": "otieno"}]}) == [
        {"id": "stop-a", "riders": []},
        {"id": "stop-b", "riders": [{"id": "otieno"}]},
        {"id": "school", "riders": []},
    ]


MORNING_STOPS = [{"id": "stop-a"}, {"id": "stop-b"}, {"id": "stop-c"}, {"id": "school"}]
EVENING_STOPS = list(reversed(MORNING_STOPS))


def test_a_run_calls_only_where_its_children_get_on_then_the_school():
    assert [s["id"] for s in run_stops_used(
        MORNING_STOPS, RIDERS, "route-kilimani", JUNIOR_AM)] == ["stop-a", "school"]  # fmt: skip
    assert [s["id"] for s in run_stops_used(
        MORNING_STOPS, RIDERS, "route-kilimani", SENIOR_AM)] == ["stop-b", "school"]  # fmt: skip


def test_an_evening_run_leaves_school_then_drops_off_in_its_order():
    assert [s["id"] for s in run_stops_used(EVENING_STOPS, RIDERS, "route-kilimani", ALL_PM)] == [
        "school", "stop-c", "stop-b", "stop-a"]  # fmt: skip


def test_a_bus_on_one_stretch_calls_only_at_its_stretch():
    used = run_stops_used(EVENING_STOPS, RIDERS, "route-kilimani", ALL_PM, stretch=1)
    assert [s["id"] for s in used] == ["school", "stop-a"]
    used = run_stops_used(EVENING_STOPS, RIDERS, "route-kilimani", ALL_PM, stretch=2)
    assert [s["id"] for s in used] == ["school", "stop-c", "stop-b"]


def test_a_run_nobody_rides_is_just_the_school():
    assert run_stops_used(MORNING_STOPS, [], "route-kilimani", JUNIOR_AM) == [{"id": "school"}]
