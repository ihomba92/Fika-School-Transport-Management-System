"""The placing rules (Module 2, Part 4): sharing a stop within 100 m, the
cheapest place for a new stop, the times that move, names and ranking."""

import pytest

from app.students.placement import (
    cheapest_insertion,
    detour_minutes,
    far_warning,
    insert_stop,
    metres,
    nearest_metres,
    option_order,
    remove_stop,
    road_minutes,
    seat_problem,
    shared_stop,
    stop_name,
)

LNG = 36.78


def stop(id, lat, time, lng=LNG):
    return {"id": id, "name": id, "position": [lat, lng], "time": time}


# A straight road north to the school, about 1.1 km between stops.
ROUTE = [
    stop("a", -1.30, "06:30"),
    stop("b", -1.29, "06:40"),
    stop("c", -1.28, "06:50"),
    stop("school", -1.27, "07:00"),
]


def test_distances_and_road_time():
    assert metres([-1.30, LNG], [-1.29, LNG]) == pytest.approx(1112, abs=2)
    # 1 km straight is 1.4 km of road: 4.2 minutes at 20 km/h.
    assert road_minutes(1000) == pytest.approx(4.2)
    assert detour_minutes(0) == 1  # still a minute to stop


def test_a_pin_within_100_m_shares_the_stop():
    shared, distance = shared_stop(ROUTE, [-1.2905, LNG])  # 56 m from b
    assert shared["id"] == "b" and distance == 56
    assert shared_stop(ROUTE, [-1.2885, LNG]) == (None, None)  # 167 m: too far


def test_the_school_is_never_a_shared_stop():
    assert shared_stop(ROUTE, [-1.2701, LNG]) == (None, None)


def test_a_new_stop_goes_where_it_adds_least():
    # Beside the road between b and c, 200 m east of it.
    index, added = cheapest_insertion(ROUTE, [-1.285, LNG + 0.0018])
    assert index == 2  # after b, before c
    assert 60 < added < 80  # 2 × 591 m − 1,112 m
    # South of the first stop: it becomes the first stop.
    assert cheapest_insertion(ROUTE, [-1.31, LNG])[0] == 0


def test_stops_after_a_new_one_come_later_and_the_start_stays():
    # Times run forward from the start (decided 9 Dec 2026).
    stops, new = insert_stop(ROUTE, [-1.285, LNG + 0.0018], "Mbaazi Ave", "By the kiosk")
    assert [s["id"] for s in stops] == ["a", "b", None, "c", "school"]
    assert new["name"] == "Mbaazi Ave" and new["landmark"] == "By the kiosk"
    assert "06:40" < new["time"] < "06:50"
    detour = detour_minutes(cheapest_insertion(ROUTE, [-1.285, LNG + 0.0018])[1])
    assert (stops[0]["time"], stops[1]["time"]) == ("06:30", "06:40")
    assert stops[3]["time"] == f"06:{50 + detour}"
    assert stops[4]["time"] == f"07:{detour:02d}"


def test_a_new_first_stop_is_the_start_and_moves_the_rest_later():
    stops, new = insert_stop(ROUTE, [-1.31, LNG], "Langata Rd")
    assert stops[0] is new and new["time"] == "06:30"
    later = [s["time"] for s in stops[1:]]
    assert all(t > old for t, old in zip(later, ["06:30", "06:40", "06:50", "07:00"], strict=True))


def test_removing_a_stop_gives_its_minutes_back():
    stops, new = insert_stop(ROUTE, [-1.285, LNG + 0.0018], "Mbaazi Ave")
    new["id"] = "new"
    assert remove_stop(stops, "new") == ROUTE
    # Removing the first stop: the next one is the start, at the start time,
    # and everything after it comes earlier with it.
    assert [s["time"] for s in remove_stop(ROUTE, "a")] == ["06:30", "06:40", "06:50"]


@pytest.mark.parametrize(
    ("address", "name"),
    [
        ("Argwings Kodhek Rd, Kilimani", "Argwings Kodhek Rd"),
        ("  Ngong Road  ", "Ngong Road"),
        ("A, Kilimani", "New stop"),
        ("", "New stop"),
        ("x" * 80 + ", Kilimani", "x" * 60),
    ],
)
def test_a_new_stop_is_named_after_the_street(address, name):
    assert stop_name(address) == name


def test_nearest_routes_first():
    def option(name, metres, full=False):
        return {"route": {"name": name}, "stop": {"metres": metres}, "busFull": full}

    options = [
        option("Westlands", 3000),
        option("Kilimani", 80),
        option("Karen", 9000),
        option("Lavington", 600, full=True),
        option("Kileleshwa", 20),
    ]
    assert [o["route"]["name"] for o in sorted(options, key=option_order)] == [
        "Kileleshwa",
        "Kilimani",
        "Lavington",  # full, but still where it belongs: the card marks it
        "Westlands",
        "Karen",
    ]


def test_how_close_a_route_passes():
    assert nearest_metres(ROUTE, [-1.2905, LNG]) == 56  # stop b
    assert nearest_metres(ROUTE, [-1.33, LNG]) == pytest.approx(3336, abs=3)  # 3 km south of a
    school_only = [stop("school", -1.27, "07:00")]
    assert nearest_metres(school_only, [-1.28, LNG]) == pytest.approx(1112, abs=2)


@pytest.mark.parametrize(
    ("distance", "run", "warning"),
    [
        (1500, "morning", None),
        (1501, "morning", "Kilimani route is 1.5 km from Baraka's pickup point."),
        (3210, "evening", "Kilimani route is 3.2 km from Baraka's drop-off point."),
    ],
)
def test_a_route_far_from_the_pin_warns(distance, run, warning):
    assert far_warning("Kilimani route", distance, "Baraka", run) == warning


def test_a_new_stop_joins_the_stretch_around_it():
    split = [
        {**ROUTE[0], "stretch": 1},
        {**ROUTE[1], "stretch": 1},
        {**ROUTE[2], "stretch": 2},
        ROUTE[3],
    ]
    # Between b (stretch 1) and c (stretch 2): it takes c's, the stop after it.
    assert insert_stop(split, [-1.285, LNG + 0.0018], "Mbaazi Ave")[1]["stretch"] == 2
    # Between c and the school: the last stop's.
    assert insert_stop(split, [-1.275, LNG + 0.0018], "Gitanga Rd")[1]["stretch"] == 2
    # Before a: the first stop's.
    assert insert_stop(split, [-1.31, LNG], "Langata Rd")[1]["stretch"] == 1


BUS = {"number": "Bus 03", "seats": 33}


@pytest.mark.parametrize(
    ("bus", "riders", "problem"),
    [
        (BUS, 32, None),
        (BUS, 33, ("BUS_FULL", "Bus 03 on Kilimani route has no free seat on the junior pickup.")),
        (None, 0, ("NO_BUS", "Kilimani route has no bus on the junior pickup. "
                             "Give it one in the Schedule first.")),
    ],
)  # fmt: skip
def test_a_full_or_missing_bus_refuses(bus, riders, problem):
    assert seat_problem("Kilimani route", bus, riders, "Junior pickup") == problem
