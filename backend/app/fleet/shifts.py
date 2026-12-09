"""Shift rules, ported from the front end's src/lib/shifts.js and tested with
the same cases in tests/test_shift_rules.py.

A shift is one trip time on one school day. For each bus in a shift the
admin chooses who drives it and which route it runs (FR-3.2, FR-3.11).
Rows, trips, buses, drivers, routes and students are the contract's dicts.
"""

from datetime import timedelta

from app.fleet.trip_times import NAIROBI, covers_grade, current_trip, to_minutes


def school_week(day):
    """Monday to Friday of the week `day` is in. A Saturday or Sunday gives
    the week that has just ended, as in the front end."""
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=offset) for offset in range(5)]


def is_past_shift(day, trip, trips, now):
    """A finished shift can't be changed: it is a record of what happened.
    Today's shifts stay open until a later trip time is on (a driver can fall
    ill, a bus can break down while it is out)."""
    today = now.astimezone(NAIROBI).date()
    if day != today:
        return day < today
    current = current_trip(trips, now)
    return current is not None and to_minutes(current["time"]) > to_minutes(trip["time"])


def shift_rows(shifts, day, trip_id):
    return [row for row in shifts if row["date"] == day and row["tripId"] == trip_id]


# ── Students on a trip ────────────────────────────────────────────────────
# A student never has a bus of their own (decided 7 Dec 2026): they ride
# whichever bus the shift puts on their route and on the stretch of it that
# holds their stop. So a bus's riders are counted from its row's route and
# stretch, and moving a bus to another route moves its load with it.


def trip_students(students, trip):
    """Students who ride a trip: their grade is the trip's, and they have a
    route for its run (only runs in their plan have one)."""
    run = trip["run"]
    return [s for s in students if s[f"{run}RouteId"] and covers_grade(trip, s["grade"])]


def stretch_students(students, route_id, stretch, trip):
    """Students on one stretch of a route for one trip: the riders of the bus
    on that stretch."""
    run = trip["run"]
    return [
        s
        for s in trip_students(students, trip)
        if s[f"{run}RouteId"] == route_id and (s.get(f"{run}Stretch") or 1) == stretch
    ]


def row_students(students, row, trip):
    """The students a shift row's bus carries: nobody without a route."""
    if not row.get("routeId"):
        return []
    return stretch_students(students, row["routeId"], row.get("stretch") or 1, trip)


# ── Checking a shift ──────────────────────────────────────────────────────


def check_shift(rows, trip, buses, drivers, routes, students):
    """Problems in one shift, before it is saved.

    errors      {busId: message}    the shift can't be saved
    row_notes   {busId: [message]}  warnings shown on the bus's row
    shift_notes [message]           warnings about the whole shift
    """
    errors, row_notes, shift_notes = {}, {}, []
    bus_by_id = {bus["id"]: bus for bus in buses}
    driver_by_id = {driver["id"]: driver for driver in drivers}

    def note(bus_id, message):
        row_notes.setdefault(bus_id, []).append(message)

    def where(route, stretch):
        return (
            route["name"]
            if route.get("stretches", 1) == 1
            else (f"{route['name']} stretch {stretch}")
        )

    route_by_id = {route["id"]: route for route in routes}
    bus_of_stretch = {}
    bus_of_driver = {}
    for row in rows:
        bus = bus_by_id[row["busId"]]
        route = route_by_id.get(row.get("routeId"))
        if route:
            stretch = row.get("stretch") or 1
            if stretch > route.get("stretches", 1):
                errors[row["busId"]] = (
                    f"{route['name']} has {plural(route.get('stretches', 1), 'stretch')}."
                )
            elif (route["id"], stretch) in bus_of_stretch:
                other = bus_by_id[bus_of_stretch[(route["id"], stretch)]]["number"]
                # One bus per stretch of a route on a trip time (decided 7 Dec 2026).
                errors[row["busId"]] = f"{where(route, stretch)} already has {other}."
            else:
                bus_of_stretch[(route["id"], stretch)] = row["busId"]
        driver_id = row.get("driverId")
        if driver_id:
            other = bus_of_driver.get(driver_id)
            if other:
                errors[row["busId"]] = (
                    f"{driver_by_id[driver_id]['name']} is already on {bus_by_id[other]['number']}."
                )
            else:
                bus_of_driver[driver_id] = row["busId"]

        riders = row_students(students, row, trip)
        if len(riders) > bus["seats"]:
            note(row["busId"], f"{plural(len(riders), 'student')} for {bus['seats']} seats.")
        if row.get("routeId") and not driver_id:
            note(row["busId"], "No driver.")

    # A route, or a stretch of it, with students but no bus this shift.
    for route in routes:
        for stretch in range(1, route.get("stretches", 1) + 1):
            if (route["id"], stretch) in bus_of_stretch:
                continue
            stranded = stretch_students(students, route["id"], stretch, trip)
            if stranded:
                verb = "has" if len(stranded) == 1 else "have"
                shift_notes.append(
                    f"{plural(len(stranded), 'student')} on the {where(route, stretch)} {verb} "
                    "no bus on it this shift."
                )

    return {"errors": errors, "row_notes": row_notes, "shift_notes": shift_notes}


def plural(count, word):
    """plural(1, 'student') → '1 student'; plural(4, 'student') → '4 students';
    plural(2, 'stretch') → '2 stretches'."""
    if count == 1:
        return f"{count} {word}"
    return f"{count} {word}es" if word.endswith(("s", "sh", "ch", "x")) else f"{count} {word}s"


# ── Copying a shift ───────────────────────────────────────────────────────


def shift_id(day, trip_id, bus_id):
    return f"{day}-{trip_id}-{bus_id}"


def copy_shift(shifts, day, trip_id, to_days):
    """Copies one shift's rows to the same trip time on other days, replacing
    what those days had. Returns the new list of all rows."""
    source = shift_rows(shifts, day, trip_id)
    kept = [r for r in shifts if not (r["tripId"] == trip_id and r["date"] in to_days)]
    copies = [
        {**row, "id": shift_id(to_day, trip_id, row["busId"]), "date": to_day}
        for to_day in to_days
        for row in source
    ]
    return [*kept, *copies]
