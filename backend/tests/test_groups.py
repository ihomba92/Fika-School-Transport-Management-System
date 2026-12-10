"""Waiting for a route: groups and whole-group options (app/students/groups.py).

0.009° of latitude is about 1 km."""

from app.students.groups import (
    area_of,
    can_fill_bus,
    group_by_area,
    group_needs,
    group_option,
    option_order,
    refusal,
    where_they_go,
)

JUNIOR_AM = {"id": "junior-am", "name": "Junior pickup", "run": "morning", "time": "06:00",
             "firstGrade": "PP1", "lastGrade": "Grade 3"}  # fmt: skip
SENIOR_AM = {"id": "senior-am", "name": "Senior pickup", "run": "morning", "time": "06:30",
             "firstGrade": "Grade 4", "lastGrade": "Grade 9"}  # fmt: skip
ALL_PM = {"id": "all-pm", "name": "Drop-off", "run": "evening", "time": "16:00",
          "firstGrade": "PP1", "lastGrade": "Grade 9"}  # fmt: skip
TRIPS = [JUNIOR_AM, SENIOR_AM, ALL_PM]

STOP_A = {"id": "stop-a", "name": "Yaya Centre", "position": [-1.290, 36.780], "time": "06:00",
          "stretch": 1}  # fmt: skip
STOP_B = {"id": "stop-b", "name": "Valley Arcade", "position": [-1.300, 36.780], "time": "06:10",
          "stretch": 2}  # fmt: skip
SCHOOL = {"id": "school", "name": "School", "position": [-1.320, 36.780], "time": "06:30"}
KILIMANI = {"id": "route-kilimani", "name": "Kilimani route", "stops": [STOP_A, STOP_B, SCHOOL]}

BUSES = {
    "bus-01": {"id": "bus-01", "number": "Bus 01", "seats": 10},
    "bus-02": {"id": "bus-02", "number": "Bus 02", "seats": 10},
}
EVERY_STRETCH = {
    ("route-kilimani", stretch, trip["id"]): bus
    for stretch, bus in ((1, "bus-01"), (2, "bus-02"))
    for trip in TRIPS
}


def place(lat, lng=36.780, address="Argwings Kodhek Rd, Kilimani, Nairobi"):
    return {"position": [lat, lng], "address": address}


def child(id, grade="Grade 2", plan="both", at=-1.2905, dropoff=None, address=None):
    home = place(at, address=address or "Argwings Kodhek Rd, Kilimani, Nairobi")
    return {
        "id": id,
        "name": id.title(),
        "grade": grade,
        "plan": plan,
        "pickup": home if plan != "evening" else None,
        "dropoff": dropoff or (home if plan != "morning" else None),
    }


AMANI = child("amani")  # 55 m from Yaya Centre: shares it on both runs
BARAKA = child("baraka", "Grade 6", "morning", at=-1.2955,
               address="Lenana Rd, Kilimani, Nairobi")  # fmt: skip
ZURI = child("zuri", at=-1.250, address="Riverside Dr, Riverside, Nairobi")  # 4.4 km north


# ── Groups ────────────────────────────────────────────────────────────────


def test_children_near_each_other_are_one_group():
    groups = group_by_area([ZURI, BARAKA, AMANI])
    assert [g["id"] for g in groups] == ["amani+baraka", "zuri"]
    first = groups[0]
    assert [s["id"] for s in first["students"]] == ["amani", "baraka"]
    assert first["area"] == "Kilimani"
    assert first["spreadKm"] == 0.6
    assert groups[1]["area"] == "Riverside"


def test_a_child_between_two_groups_joins_them():
    # 1.2 km steps: the ends are 2.4 km apart but linked by the middle one.
    north, south = child("north", at=-1.270), child("south", at=-1.2916)
    assert len(group_by_area([north, south])) == 2
    middle = child("middle", at=-1.2808)
    assert [g["id"] for g in group_by_area([north, south, middle])] == ["middle+north+south"]


def test_an_evening_only_child_is_grouped_by_their_drop_off():
    akinyi = child("akinyi", plan="evening", at=-1.2905)
    assert akinyi["pickup"] is None
    assert [g["id"] for g in group_by_area([akinyi, AMANI])] == ["akinyi+amani"]


def test_the_area_is_the_part_after_the_street():
    assert area_of("Argwings Kodhek Rd, Kilimani, Nairobi") == "Kilimani"
    assert area_of("Ruaka, Nairobi") == "Ruaka"
    assert area_of("") == "Nairobi"


def test_what_a_group_needs_on_each_trip_time():
    assert group_needs([AMANI, BARAKA], TRIPS) == {"junior-am": 1, "senior-am": 1, "all-pm": 1}
    assert not can_fill_bus([AMANI, BARAKA])
    assert can_fill_bus([child(f"c{i}") for i in range(15)])


# ── Where each child would board ──────────────────────────────────────────


def test_each_child_shares_a_stop_within_100_m_or_gets_their_own():
    stops, stretch_of, added = where_they_go(KILIMANI["stops"], [AMANI, BARAKA])
    assert added == 1  # Baraka's; Amani shares Yaya Centre morning and evening
    assert [s["name"] for s in stops] == ["Yaya Centre", "Lenana Rd", "Valley Arcade", "School"]
    assert stretch_of == {("amani", "morning"): 1, ("amani", "evening"): 1,
                          ("baraka", "morning"): 2}  # fmt: skip


def test_a_second_child_shares_the_stop_the_first_one_made():
    neighbour = child("neema", "Grade 6", "morning", at=-1.2958)  # 33 m from Baraka
    _, stretch_of, added = where_they_go(KILIMANI["stops"], [BARAKA, neighbour])
    assert added == 1
    assert stretch_of[("neema", "morning")] == 2


# ── One route for the group ───────────────────────────────────────────────


def option(students=(AMANI, BARAKA), on_routes=EVERY_STRETCH, loads=None, trips=TRIPS):
    return group_option(KILIMANI, list(students), trips, on_routes, loads or {}, BUSES)


def test_a_route_with_room_fits_the_whole_group():
    found = option()
    assert found["route"] == {"id": "route-kilimani", "name": "Kilimani route"}
    assert found["newStops"] == 1
    assert found["metres"] == 500  # Baraka, halfway between two stops
    assert found["warning"] is None
    assert found["fits"] and found["problem"] is None
    assert [(e["trip"]["id"], e["stretch"], e["bus"]["number"], e["free"], e["needs"])
            for e in found["seats"]] == [
        ("junior-am", 1, "Bus 01", 10, 1),
        ("senior-am", 2, "Bus 02", 10, 1),
        ("all-pm", 1, "Bus 01", 10, 1),
    ]  # fmt: skip


def test_a_bus_without_room_for_everyone_refuses_the_whole_group():
    full = option(loads={("route-kilimani", 2, "senior-am"): 10})
    assert not full["fits"] and full["problem"] == "BUS_FULL"
    assert full["seats"][1]["free"] == 0
    assert refusal(full, [AMANI, BARAKA], TRIPS) == (
        "BUS_FULL",
        "Bus 02 has 0 free seats on stretch 2 of the senior pickup, not 1.",
    )
    one_left = option(students=[AMANI, child("baba", at=-1.2906)],
                      loads={("route-kilimani", 1, "junior-am"): 9})  # fmt: skip
    assert refusal(one_left, [], TRIPS) == (
        "BUS_FULL",
        "Bus 01 has 1 free seat on the junior pickup, not 2.",
    )


def test_a_stretch_without_a_bus_refuses_the_group():
    no_bus = {k: v for k, v in EVERY_STRETCH.items() if k[1] == 1}
    found = option(on_routes=no_bus)
    assert found["problem"] == "NO_BUS"
    assert found["seats"][1]["bus"] is None and found["seats"][1]["free"] == 0
    assert refusal(found, [AMANI, BARAKA], TRIPS) == (
        "NO_BUS",
        "Kilimani route has no bus on stretch 2 of the senior pickup. "
        "Give it one in the Schedule first.",
    )


def test_a_grade_without_a_trip_time_refuses_the_group():
    found = option(trips=[JUNIOR_AM, SENIOR_AM])
    assert found["problem"] == "NO_TRIP"
    assert refusal(found, [AMANI, BARAKA], [JUNIOR_AM, SENIOR_AM]) == (
        "NO_TRIP",
        "No trip time covers Grade 2 on the drop-off yet. Add one in Fleet first.",
    )


def test_a_far_route_warns_about_the_farthest_child():
    found = option(students=[ZURI])
    assert found["metres"] == 4448
    assert found["warning"] == "Zuri's pickup is 4.4 km from this route."
    assert refusal(option(), [AMANI, BARAKA], TRIPS) is None


def test_routes_that_fit_come_first_then_nearest():
    near_full = {"route": {"name": "Kilimani route"}, "fits": False, "metres": 50}
    far_room = {"route": {"name": "Ruaka route"}, "fits": True, "metres": 3000}
    near_room = {"route": {"name": "Lavington route"}, "fits": True, "metres": 900}
    ordered = sorted([near_full, far_room, near_room], key=option_order)
    assert [o["route"]["name"] for o in ordered] == [
        "Lavington route", "Ruaka route", "Kilimani route"]  # fmt: skip
