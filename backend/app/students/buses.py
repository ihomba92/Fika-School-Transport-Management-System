"""Which bus a student boards (decided 7 Dec 2026): never their own, always
the one the Schedule has on their route, on the stretch of it that holds
their stop, for their trip time that day.

A day without a saved row for that route uses the latest one before it,
the route's usual bus, so weekends and weeks not yet planned still show
the bus the child will most likely board.
"""

from datetime import timedelta

from sqlalchemy.orm import selectinload

from app.extensions import db
from app.fleet.trip_times import trip_for
from app.models import PlaceKind, Shift, Stage, Student

# How far back to look for a route's usual bus.
LOOK_BACK = timedelta(days=60)
KIND_OF_RUN = {"morning": PlaceKind.PICKUP, "evening": PlaceKind.DROPOFF}


def route_buses(day):
    """{(route id, stretch, trip id): bus id} on `day`, each from that day's
    Schedule row or else the latest one before it."""
    rows = db.session.execute(
        db.select(Shift.route_id, Shift.stretch, Shift.trip_id, Shift.bus_id)
        .where(Shift.route_id.is_not(None), Shift.date <= day, Shift.date >= day - LOOK_BACK)
        .order_by(Shift.date.desc(), Shift.bus_id)
    ).all()
    buses = {}
    for route_id, stretch, trip_id, bus_id in rows:
        buses.setdefault((route_id, stretch, trip_id), bus_id)
    return buses


def stretch_of(student, run):
    """The stretch of the student's stop on that run; 1 before they have one."""
    place = student.place(KIND_OF_RUN[run])
    stop = place.stop if place is not None and place.stop_id else None
    return stop.stretch if stop is not None else 1


def bus_of(student, run, trips, buses):
    """The bus id the student boards on `run`, or None: not on a route for
    that run, no trip time for their grade, or no bus on that stretch."""
    route_id = getattr(student, f"{run}_route_id")
    trip = trip_for(trips, run, student.grade) if route_id and run in student.plan.runs else None
    if trip is None:
        return None
    return buses.get((route_id, stretch_of(student, run), trip["id"]))


# ── Riders for Fleet's counts (Modules 4 and 5, Part 2) ───────────────────


def seat_of(student, run):
    """{"routeId", "stopId", "stretch"} on `run`, or None without a route."""
    route_id = getattr(student, f"{run}_route_id")
    if not route_id or run not in student.plan.runs:
        return None
    place = student.place(KIND_OF_RUN[run])
    return {
        "routeId": route_id,
        "stopId": place.stop_id if place is not None else None,
        "stretch": stretch_of(student, run),
    }


def rider_of(student):
    """A student as app/fleet/riders.py counts them."""
    return {
        "id": student.id,
        "name": student.name,
        "grade": student.grade,
        "plan": student.plan.value,
        "morning": seat_of(student, "morning"),
        "evening": seat_of(student, "evening"),
    }


def on_route_riders():
    """Every student on a route, read once, as riders."""
    students = db.session.scalars(
        db.select(Student)
        .where(Student.stage == Stage.ON_ROUTE)
        .options(selectinload(Student.places))
        .order_by(Student.id)
    ).all()
    return [rider_of(s) for s in students]
