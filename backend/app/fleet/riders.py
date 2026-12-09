"""Who rides which trip, route, stretch and stop (Modules 4 and 5, Part 2).

Fleet was built before students existed and counted nobody. These rules
count them. They are pure: the routes read the students once and pass them
in as riders, the contract-like dicts below, so the same cases can be
tested without a database (tests/test_riders.py).

A rider:
    {"id", "name", "grade", "plan": "both" | "morning" | "evening",
     "morning": {"routeId", "stopId", "stretch"} | None,
     "evening": {"routeId", "stopId", "stretch"} | None}

A run is None when it is outside the plan or the child has no route for it.
`stopId` is None while their pin has no stop yet; `stretch` is that stop's
stretch, 1 without one. A student never has a bus of their own (decided
7 Dec 2026): the bus is the one the Schedule has on their route and
stretch, so loads are counted by (route, stretch, trip time).
"""

from app.fleet.trip_times import covers_grade

PLAN_RUNS = {"both": ("morning", "evening"), "morning": ("morning",), "evening": ("evening",)}
SCHOOL = "school"


# ── One rider on one trip time ────────────────────────────────────────────


def seat_on(rider, trip):
    """The rider's {"routeId", "stopId", "stretch"} on `trip`, or None: the
    run is outside their plan, they have no route for it, or the trip time
    is for other grades."""
    run = trip["run"]
    if run not in PLAN_RUNS[rider["plan"]] or not covers_grade(trip, rider["grade"]):
        return None
    seat = rider.get(run)
    return seat if seat and seat.get("routeId") else None


def trip_riders(riders, trip):
    """The riders on `trip`, each with their seat: [(rider, seat)]."""
    found = []
    for rider in riders:
        seat = seat_on(rider, trip)
        if seat is not None:
            found.append((rider, seat))
    return found


# ── Counts for the Fleet screens ──────────────────────────────────────────


def trip_counts(riders, trips):
    """{trip id: riders}, for the Trip times screen. A trip time nobody rides is 0."""
    return {trip["id"]: len(trip_riders(riders, trip)) for trip in trips}


def route_load(riders, route_id, trips, stretch=None):
    """{trip id: riders} on one route, or on one stretch of it: how many seats
    the route (or the bus on that stretch) needs on each trip time."""
    return {
        trip["id"]: sum(
            1
            for _, seat in trip_riders(riders, trip)
            if seat["routeId"] == route_id and (stretch is None or seat["stretch"] == stretch)
        )
        for trip in trips
    }


def bus_loads(riders, trips, on_routes):
    """{bus id: {trip id: riders}}: each rider counts on the bus the Schedule
    has on their route and stretch for that trip time.

    on_routes  {(route id, stretch, trip id): bus id}, from route_buses(day)
               or one shift's rows. A rider whose stretch has no bus counts
               on nobody.
    """
    loads = {}
    for trip in trips:
        for _, seat in trip_riders(riders, trip):
            bus = on_routes.get((seat["routeId"], seat["stretch"], trip["id"]))
            if bus is not None:
                per_trip = loads.setdefault(bus, {})
                per_trip[trip["id"]] = per_trip.get(trip["id"], 0) + 1
    return loads


def load_of(loads, bus_id, trips):
    """One bus's load with every trip time: {trip id: riders}, 0 when none."""
    mine = loads.get(bus_id, {})
    return {trip["id"]: mine.get(trip["id"], 0) for trip in trips}


# ── Stops ─────────────────────────────────────────────────────────────────


def stop_riders(riders, route_id, trip):
    """Who gets on (pickup) or off (drop-off) at each stop of a route on
    `trip`, by name: ({stop id: [{"id", "name", "grade"}]}, riders with no
    stop yet)."""
    at_stop, without_stop = {}, 0
    for rider, seat in trip_riders(riders, trip):
        if seat["routeId"] != route_id:
            continue
        if seat.get("stopId") is None:
            without_stop += 1
            continue
        at_stop.setdefault(seat["stopId"], []).append(
            {"id": rider["id"], "name": rider["name"], "grade": rider["grade"]}
        )
    for names in at_stop.values():
        names.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return at_stop, without_stop


def with_riders(stops, at_stop):
    """A route's stops (run_stops, school included) with their riders, for
    the Routes screen. The school has none."""
    return [{**stop, "riders": at_stop.get(stop["id"], [])} for stop in stops]


def run_stops_used(stops, riders, route_id, trip, stretch=None):
    """The stops a run calls at (decided 9 Dec 2026): only those where one of
    its children gets on or off, then the school, in the run's order. With a
    stretch, only that stretch's stops: the bus on it picks up nobody else.
    This is the list the driver will see (Module 6).

    stops  run_stops(route, trip): pickup order on a morning, reversed on an
           evening, the school's stop (id "school") included.
    """
    used = {
        seat["stopId"]
        for _, seat in trip_riders(riders, trip)
        if seat["routeId"] == route_id
        and seat.get("stopId")
        and (stretch is None or seat["stretch"] == stretch)
    }
    return [stop for stop in stops if stop["id"] == SCHOOL or stop["id"] in used]
