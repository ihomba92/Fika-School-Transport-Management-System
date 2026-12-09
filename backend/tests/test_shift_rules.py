"""The shift rules: the same cases as the front end's src/lib/shifts.test.js."""

from datetime import date, datetime

from app.fleet.shifts import (
    check_shift,
    copy_shift,
    is_past_shift,
    row_students,
    school_week,
    shift_rows,
    stretch_students,
)

senior_pickup = {
    "id": "am-senior",
    "name": "Senior pickup",
    "run": "morning",
    "time": "06:00",
    "firstGrade": "Grade 4",
    "lastGrade": "Grade 9",
}
junior_pickup = {
    "id": "am-junior",
    "name": "Junior pickup",
    "run": "morning",
    "time": "08:00",
    "firstGrade": "PP1",
    "lastGrade": "Grade 3",
}
junior_dropoff = {
    "id": "pm-junior",
    "name": "Junior drop-off",
    "run": "evening",
    "time": "14:00",
    "firstGrade": "PP1",
    "lastGrade": "Grade 3",
}
trips = [junior_dropoff, junior_pickup, senior_pickup]


# ── school_week ───────────────────────────────────────────────────────────


def test_gives_monday_to_friday_of_the_week():
    week = [date(2026, 10, d) for d in range(12, 17)]
    assert school_week(date(2026, 10, 13)) == week
    assert school_week(date(2026, 10, 12)) == week
    assert school_week(date(2026, 10, 18)) == week  # Sunday


# ── is_past_shift ─────────────────────────────────────────────────────────


def at(clock):
    return datetime.fromisoformat(f"2026-10-13T{clock}:00+03:00")


def test_keeps_todays_shift_open_until_a_later_trip_time_is_on():
    today, yesterday, tomorrow = date(2026, 10, 13), date(2026, 10, 12), date(2026, 10, 14)
    assert not is_past_shift(today, senior_pickup, trips, at("06:52"))
    assert is_past_shift(today, senior_pickup, trips, at("08:05"))
    assert not is_past_shift(today, junior_pickup, trips, at("08:05"))
    assert is_past_shift(yesterday, junior_dropoff, trips, at("06:52"))
    assert not is_past_shift(tomorrow, senior_pickup, trips, at("15:00"))


def test_reads_today_in_nairobi_whatever_the_servers_timezone():
    # 22:30 UTC on the 12th is 01:30 on the 13th in Nairobi: the 12th is over.
    late = datetime.fromisoformat("2026-10-12T22:30:00+00:00")
    assert is_past_shift(date(2026, 10, 12), junior_dropoff, trips, late)
    assert not is_past_shift(date(2026, 10, 13), senior_pickup, trips, late)


# ── whose bus it is, and check_shift ──────────────────────────────────────────

buses = [
    {"id": "bus-01", "number": "Bus 01", "seats": 3},
    {"id": "bus-02", "number": "Bus 02", "seats": 40},
    {"id": "bus-08", "number": "Bus 08", "seats": 33},
]
drivers = [{"id": "mary", "name": "Mary Achieng"}, {"id": "john", "name": "John Kamau"}]
routes = [
    {"id": "lavington", "name": "Lavington route", "stretches": 1},
    {"id": "ruaka", "name": "Ruaka route", "stretches": 2},
]


def student(id, route_id, grade="Grade 6", stretch=1):
    return {
        "id": id,
        "grade": grade,
        "morningRouteId": route_id,
        "morningStretch": stretch,
        "eveningRouteId": None,
        "eveningStretch": None,
    }


students = [
    student("a", "lavington"),
    student("b", "lavington"),
    student("c", "lavington"),
    student("d", "lavington"),
    student("e", "ruaka"),
    student("g", "ruaka", stretch=2),
    # A junior on the Lavington route: rides the junior pickup, not the senior one.
    student("f", "lavington", "PP2"),
]


def row(bus_id, driver_id, route_id, stretch=1):
    return {"busId": bus_id, "driverId": driver_id, "routeId": route_id, "stretch": stretch}


def check(rows, trip=senior_pickup):
    return check_shift(rows, trip, buses, drivers, routes, students)


def test_counts_a_buss_riders_from_its_route_and_stretch():
    assert len(row_students(students, row("bus-01", None, "lavington"), senior_pickup)) == 4
    assert len(row_students(students, row("bus-01", None, "lavington"), junior_pickup)) == 1
    assert len(row_students(students, row("bus-01", None, "lavington"), junior_dropoff)) == 0
    assert len(row_students(students, row("bus-02", None, "ruaka", 2), senior_pickup)) == 1
    # A bus with no route carries nobody.
    assert row_students(students, row("bus-01", None, None), senior_pickup) == []
    assert len(stretch_students(students, "ruaka", 1, senior_pickup)) == 1


def test_moving_a_bus_to_another_route_moves_its_load():
    assert check([row("bus-01", "mary", "lavington")])["row_notes"]["bus-01"] == [
        "4 students for 3 seats."
    ]
    assert "bus-01" not in check([row("bus-01", "mary", "ruaka")])["row_notes"]


def test_refuses_one_driver_on_two_buses():
    result = check([row("bus-01", "mary", "lavington"), row("bus-02", "mary", "ruaka")])
    assert result["errors"] == {"bus-02": "Mary Achieng is already on Bus 01."}


def test_refuses_two_buses_on_one_route_not_split():
    # One bus per stretch of a route (decided 7 Dec 2026).
    result = check([row("bus-01", "mary", "lavington"), row("bus-02", "john", "lavington")])
    assert result["errors"] == {"bus-02": "Lavington route already has Bus 01."}


def test_a_split_route_takes_a_bus_per_stretch():
    split = [{"id": "ruaka", "name": "Ruaka route", "stretches": 2}]
    rows = [row("bus-01", "mary", "ruaka", 1), row("bus-02", "john", "ruaka", 2)]
    assert check_shift(rows, senior_pickup, buses, drivers, split, [])["errors"] == {}
    twice = [row("bus-01", "mary", "ruaka", 2), row("bus-02", "john", "ruaka", 2)]
    assert check_shift(twice, senior_pickup, buses, drivers, split, [])["errors"] == {
        "bus-02": "Ruaka route stretch 2 already has Bus 01."
    }
    beyond = [row("bus-01", "mary", "ruaka", 3)]
    assert check_shift(beyond, senior_pickup, buses, drivers, split, [])["errors"] == {
        "bus-01": "Ruaka route has 2 stretches."
    }


def test_warns_about_seats_missing_drivers_and_stretches_without_a_bus():
    result = check(
        [
            row("bus-01", None, "lavington"),
            row("bus-02", "john", "ruaka"),
            row("bus-08", None, None),
        ]
    )
    assert result["row_notes"]["bus-01"] == ["4 students for 3 seats.", "No driver."]
    assert "bus-02" not in result["row_notes"]
    assert "bus-08" not in result["row_notes"]
    assert result["shift_notes"] == [
        "1 student on the Ruaka route stretch 2 has no bus on it this shift."
    ]
    nobody = check([])
    assert nobody["shift_notes"] == [
        "4 students on the Lavington route have no bus on it this shift.",
        "1 student on the Ruaka route stretch 1 has no bus on it this shift.",
        "1 student on the Ruaka route stretch 2 has no bus on it this shift.",
    ]


def test_only_counts_the_students_of_the_trips_grades():
    result = check([row("bus-01", "mary", "lavington")], junior_pickup)
    assert "bus-01" not in result["row_notes"]
    assert result["shift_notes"] == []


# ── copy_shift ────────────────────────────────────────────────────────────


def test_copies_a_shift_to_other_days_replacing_those_days_rows():
    def saved(id, day, trip_id, driver_id, route_id):
        return {"id": id, "date": day, "tripId": trip_id, "busId": "bus-01",
                "driverId": driver_id, "routeId": route_id}  # fmt: skip

    shifts = [
        saved("x1", "2026-10-12", "am-senior", "mary", "lavington"),
        saved("x2", "2026-10-13", "am-senior", "john", "ruaka"),
        saved("x3", "2026-10-13", "am-junior", "john", "ruaka"),
    ]
    copied = copy_shift(shifts, "2026-10-12", "am-senior", ["2026-10-13", "2026-10-14"])
    assert shift_rows(copied, "2026-10-13", "am-senior") == [
        {
            "id": "2026-10-13-am-senior-bus-01",
            "date": "2026-10-13",
            "tripId": "am-senior",
            "busId": "bus-01",
            "driverId": "mary",
            "routeId": "lavington",
        }
    ]
    assert len(shift_rows(copied, "2026-10-14", "am-senior")) == 1
    # The other trip time is untouched.
    assert shift_rows(copied, "2026-10-13", "am-junior")[0]["driverId"] == "john"
