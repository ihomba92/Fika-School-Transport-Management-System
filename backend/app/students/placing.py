"""Putting a child on a route, in the database (Module 2, Part 4): the
options the card shows, and the save that makes, shares and removes stops.
The arithmetic is in placement.py; this module reads and writes rows."""

import secrets
from datetime import time

from app.extensions import db
from app.fleet.trip_times import trip_for
from app.models import Bus, Place, Route, Stop
from app.routing import refresh_road
from app.students.buses import KIND_OF_RUN, route_buses
from app.students.listing import bus_loads
from app.students.placement import (
    cheapest_insertion,
    far_warning,
    insert_stop,
    nearest_metres,
    option_order,
    remove_stop,
    seat_problem,
    shared_stop,
    stop_name,
    stretch_at,
)
from app.students.rules import first_name

RUNS = ("morning", "evening")


class PlacementRefused(Exception):
    """A run can't be saved: (code, message), the contract's 409."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ── What the Schedule carries ─────────────────────────────────────────────


class Seats:
    """Buses and who boards them on `day`, read once for a whole request."""

    def __init__(self, trips, day, riders):
        self.trips = trips
        self.on_routes = route_buses(day)
        self.buses = {b.id: b for b in db.session.scalars(db.select(Bus))}
        self._riders = riders  # [(student, morning bus, evening bus)]
        self._loads = None

    def loads(self, without):
        """{bus: {trip: riders}}, leaving out the student being placed."""
        return bus_loads(
            [(s.grade, s.plan, m, e) for s, m, e in self._riders if s.id != without.id],
            self.trips,
        )

    def bus(self, route_id, stretch, trip_id):
        bus_id = self.on_routes.get((route_id, stretch, trip_id))
        found = self.buses.get(bus_id)
        return found.to_dict() if found else None


# ── The options on the card ───────────────────────────────────────────────


def where_it_would_go(stops, pin):
    """The stop a pin would get on a route: shared, or new at the cheapest
    place. Returns (the card's stop, its stretch)."""
    shared, distance = shared_stop(stops, pin)
    if shared is not None:
        stop = {"shared": True, "id": shared["id"], "name": shared["name"],
                "metres": distance, "time": shared["time"]}  # fmt: skip
        return stop, shared.get("stretch", 1)
    index, _ = cheapest_insertion(stops, pin)
    _, new = insert_stop(stops, pin, "")
    stop = {"shared": False, "metres": nearest_metres(stops, pin), "time": new["time"]}
    return stop, stretch_at(stops, index)


def run_options(student, run, trip, routes, seats):
    """Every route for one run, nearest first, as the card lists them."""
    place = student.place(KIND_OF_RUN[run])
    pin = [place.latitude, place.longitude]
    loads = seats.loads(student)
    options = []
    for route in routes:
        stops = route.to_dict()["stops"]
        stop, stretch = where_it_would_go(stops, pin)
        if not stop["shared"]:
            stop["name"] = stop_name(place.address)
        distance = nearest_metres(stops, pin)
        stop["metres"] = distance if not stop["shared"] else stop["metres"]
        bus = seats.bus(route.id, stretch, trip["id"]) if trip else None
        riders = loads.get(bus["id"], {}).get(trip["id"], 0) if bus else 0
        problem = seat_problem(route.name, bus, riders, trip["name"]) if trip else None
        options.append(
            {
                "route": {"id": route.id, "name": route.name},
                "stop": stop,
                "stretch": stretch,
                "bus": {**bus, "riders": riders} if bus else None,
                "busFull": bool(problem),
                "problem": {"code": problem[0], "message": problem[1]} if problem else None,
                "warning": far_warning(route.name, distance, first_name(student.name), run),
                "isCurrent": getattr(student, f"{run}_route_id") == route.id,
            }
        )
    return sorted(options, key=option_order)


def placement_options(student, trips, seats):
    """GET …/placement: each run of the plan with its trip time, the
    child's place and every route as an option."""
    routes = db.session.scalars(db.select(Route)).all()
    answer = {}
    for run in RUNS:
        if run not in student.plan.runs:
            answer[run] = None
            continue
        trip = trip_for(trips, run, student.grade)
        place = student.place(KIND_OF_RUN[run])
        answer[run] = {
            "trip": {"id": trip["id"], "name": trip["name"], "time": trip["time"]}
            if trip
            else None,
            "place": place.to_dict(),
            "options": run_options(student, run, trip, routes, seats),
        }
    return answer


# ── Saving ────────────────────────────────────────────────────────────────


def check_run(student, run, route, trip, seats):
    """Refuses a run before anything is written: no trip time for the grade,
    or no bus with a free seat on the stretch the child's stop falls in."""
    run_words = "pickup" if run == "morning" else "drop-off"
    if trip is None:
        raise PlacementRefused(
            "NO_TRIP",
            f"No trip time covers {student.grade} on the {run_words} yet. Add one in Fleet first.",
        )
    place = student.place(KIND_OF_RUN[run])
    if getattr(student, f"{run}_route_id") == route.id and place.stop_id:
        return  # staying where they are: their seat is already theirs
    _, stretch = where_it_would_go(route.to_dict()["stops"], [place.latitude, place.longitude])
    bus = seats.bus(route.id, stretch, trip["id"])
    riders = seats.loads(student).get(bus["id"], {}).get(trip["id"], 0) if bus else 0
    problem = seat_problem(route.name, bus, riders, trip["name"])
    if problem:
        raise PlacementRefused(*problem)


def _clock(text):
    return time.fromisoformat(text)


def _write_times(route, stops):
    """Writes the times and order of `stops` (dicts, school last) back to
    the route's rows."""
    rows = {s.id: s for s in route.stops}
    for position, values in enumerate(stops[:-1]):
        row = rows[values["id"]]
        row.position = position
        row.arrives_at = _clock(values["time"])
    route.stops.sort(key=lambda row: row.position)  # the list in the new order too


def remove_if_unused(stop_id):
    """Removes a stop no child's place points at any more; the stops before
    it start later again. Returns True if it went."""
    stop = db.session.get(Stop, stop_id) if stop_id else None
    if stop is None:
        return False
    db.session.flush()
    used = db.session.scalar(
        db.select(db.func.count()).select_from(Place).where(Place.stop_id == stop_id)
    )
    if used:
        return False
    route = stop.route
    remaining = remove_stop(route.to_dict()["stops"], stop_id)
    route.stops.remove(stop)  # delete-orphan deletes the row
    db.session.flush()
    _write_times(route, remaining)
    refresh_road(route)  # the road and every time, now without that stop
    return True


def place_run(student, run, route):
    """Puts the child's place for `run` on a stop of `route`: shares one
    within 100 m or makes one. The stop they leave goes if nobody uses it."""
    place = student.place(KIND_OF_RUN[run])
    pin = [place.latitude, place.longitude]
    left = place.stop_id
    if left:
        current = db.session.get(Stop, left)
        if current is not None and current.route_id == route.id:
            stops = route.to_dict()["stops"]
            shared, _ = shared_stop(stops, pin)
            if shared is not None and shared["id"] == left:
                setattr(student, f"{run}_route_id", route.id)
                return current  # already on this route, at a stop by their pin
    place.stop_id = None
    remove_if_unused(left)

    stops = route.to_dict()["stops"]
    shared, _ = shared_stop(stops, pin)
    if shared is not None:
        stop = db.session.get(Stop, shared["id"])
    else:
        name = stop_name(place.address)
        moved, new = insert_stop(stops, pin, name, place.landmark)
        stop = Stop(
            id=f"{route.id}-{secrets.token_hex(4)}",
            name=name,
            landmark=place.landmark,
            latitude=pin[0],
            longitude=pin[1],
            arrives_at=_clock(new["time"]),
            stretch=new["stretch"],
            position=moved.index(new),
        )
        route.stops.append(stop)
        db.session.flush()
        new["id"] = stop.id
        _write_times(route, moved)
        refresh_road(route)  # the road and every time, with the new stop
    place.stop_id = stop.id
    setattr(student, f"{run}_route_id", route.id)
    return stop


def leave_run(student, run):
    """The run is no longer in the plan: no route, and its stop goes if
    nobody else uses it."""
    setattr(student, f"{run}_route_id", None)
    place = student.place(KIND_OF_RUN[run])
    if place is not None and place.stop_id:
        left, place.stop_id = place.stop_id, None
        remove_if_unused(left)
