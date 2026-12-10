"""Waiting for a route (Modules 4 and 5, Part 3): taking a student off their
route, the Routes page's groups of students waiting again, approving a
group onto one route, and dismissing a group (api/openapi.yaml). The rules
are in groups.py; this module reads and writes rows."""

from flask import request
from flask_jwt_extended import current_user
from sqlalchemy.orm import selectinload

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet.riders import trip_riders
from app.logs import log
from app.models import Bus, DismissedGroup, NotOnRoute, PlaceKind, Route, Stage, Student
from app.students import bp
from app.students.admin_students import admin_only, nairobi_today
from app.students.applications import NOT_FOUND
from app.students.buses import on_route_riders, route_buses
from app.students.groups import (
    can_fill_bus,
    group_by_area,
    group_needs,
    group_option,
    option_order,
    refusal,
)
from app.students.placing import RUNS, leave_run, place_run
from app.students.routes import active_trips
from app.students.rules import first_name
from app.students.schemas import ApproveGroupSchema, group_id_ok

NOT_WAITING = "Some of these students are no longer waiting for a route. Reload to see the latest."


# ── Take off route ────────────────────────────────────────────────────────


@bp.post("/admin/students/<student_id>/take-off-route")
@admin_only
def take_off_route(student_id):
    """Off both runs' routes; their pins stay and stops nobody uses go.
    They wait on Students and in a group on the Routes page."""
    student = db.session.scalar(
        db.select(Student).where(Student.id == student_id).with_for_update()
    )
    if student is None:
        raise ApiError(404, "NOT_FOUND", NOT_FOUND)
    if student.stage != Stage.ON_ROUTE:
        raise ApiError(
            409,
            "NOT_ON_ROUTE",
            f"{first_name(student.name)} isn't on a route. Reload to see the latest.",
        )
    routes = {run: getattr(student, f"{run}_route_id") for run in RUNS}
    for run in RUNS:
        leave_run(student, run)
    try:
        student.take_off_route()
    except NotOnRoute:  # pragma: no cover - checked just above, under the lock
        raise ApiError(409, "NOT_ON_ROUTE", NOT_WAITING) from None
    db.session.commit()
    # Module 8 tells the parent; until then it is a log line.
    log.info("student.taken_off_route", student_id=student.id, routes=routes)
    return "", 204


# ── The groups ────────────────────────────────────────────────────────────


def waiting_json(student):
    """A student taken off a route, as groups.py reads them."""

    def place(kind):
        found = student.place(kind)
        if found is None:
            return None
        return {"position": [found.latitude, found.longitude], "address": found.address}

    return {
        "id": student.id,
        "name": student.name,
        "grade": student.grade,
        "plan": student.plan.value,
        "pickup": place(PlaceKind.PICKUP),
        "dropoff": place(PlaceKind.DROPOFF),
    }


def waiting_students(ids=None, lock=False):
    query = (
        db.select(Student)
        .where(Student.stage == Stage.NEEDS_ROUTE, Student.joined_at.is_not(None))
        .options(selectinload(Student.places))
        .order_by(Student.id)
    )
    if ids is not None:
        query = query.where(Student.id.in_(ids))
    if lock:
        query = query.with_for_update()
    return db.session.scalars(query).all()


class Board:
    """What a group's options are weighed against, read once per request:
    the trip times, every route, today's bus on each route stretch, its
    seats, and how many already ride it."""

    def __init__(self):
        self.trips = active_trips()
        self.routes = [r.to_dict() for r in db.session.scalars(db.select(Route))]
        self.on_routes = route_buses(nairobi_today())
        self.buses = {
            b.id: {"id": b.id, "number": b.number, "seats": b.seats}
            for b in db.session.scalars(db.select(Bus))
        }
        self.loads = {}
        riders = on_route_riders()
        for trip in self.trips:
            for _, seat in trip_riders(riders, trip):
                key = (seat["routeId"], seat["stretch"], trip["id"])
                self.loads[key] = self.loads.get(key, 0) + 1

    def option(self, route, students):
        return group_option(route, students, self.trips, self.on_routes, self.loads, self.buses)

    def options(self, students):
        return sorted((self.option(r, students) for r in self.routes), key=option_order)


@bp.get("/admin/placements")
@admin_only
def get_waiting_groups():
    """Students taken off a route, grouped by where they live, each group
    with every route it could go on, best first. Dismissed groups are left
    out until they change."""
    waiting = [waiting_json(s) for s in waiting_students()]
    groups = group_by_area(waiting)
    dismissed = set(db.session.scalars(db.select(DismissedGroup.group_id)))
    shown = [g for g in groups if g["id"] not in dismissed]
    board = Board()
    return {
        "groups": [
            {
                "id": group["id"],
                "area": group["area"],
                "students": [
                    {"id": s["id"], "name": s["name"], "grade": s["grade"], "plan": s["plan"]}
                    for s in group["students"]
                ],
                "spreadKm": group["spreadKm"],
                "needs": group_needs(group["students"], board.trips),
                "canFillBus": can_fill_bus(group["students"]),
                "options": board.options(group["students"]),
            }
            for group in shown
        ],
        "waitingCount": len(waiting),
        "dismissedCount": len(groups) - len(shown),
        "trips": board.trips,
    }


# ── Approve and dismiss ───────────────────────────────────────────────────


@bp.post("/admin/placements/approve")
@admin_only
def approve_group():
    """The whole group onto one route, or nobody: each child's pins become
    stops, shared within 100 m or new, in name order as the options were
    worked out, and the Schedule's buses must have room on every trip time."""
    body = ApproveGroupSchema().load(request.get_json(silent=True) or {})
    route = db.session.get(Route, body["routeId"])
    if route is None:
        raise ApiError(404, "NOT_FOUND", "We could not find that route.")
    students = waiting_students(body["studentIds"], lock=True)
    if len(students) != len(body["studentIds"]):
        raise ApiError(409, "NOT_WAITING", NOT_WAITING)
    students.sort(key=lambda s: (s.name.lower(), s.id))
    sent = [waiting_json(s) for s in students]

    board = Board()
    option = board.option(route.to_dict(), sent)
    refused = refusal(option, sent, board.trips)
    if refused:
        raise ApiError(409, *refused)

    before = len(route.stops)
    when = now()
    for student in students:
        # On a route first, so no row is ever written with a route but not
        # on one (the check route_only_when_on_route).
        student.place_on_route(when)
        for run in student.plan.runs:
            place_run(student, run, route)
    new_stops = len(route.stops) - before
    db.session.commit()
    # Module 8 tells the parents; until then it is a log line.
    log.info(
        "group.placed",
        route_id=route.id,
        student_ids=[s.id for s in students],
        new_stops=new_stops,
    )
    return {
        "route": {"id": route.id, "name": route.name},
        "placed": len(students),
        "newStops": new_stops,
    }


@bp.post("/admin/placements/<group_id>/dismiss")
@admin_only
def dismiss_group(group_id):
    """Hides the group until a child joins or leaves it. Dismissing twice
    is the same as once."""
    if not group_id_ok(group_id):
        raise ApiError(404, "NOT_FOUND", "We could not find that group. Reload to see the latest.")
    if db.session.get(DismissedGroup, group_id) is None:
        db.session.add(DismissedGroup(group_id=group_id, dismissed_by=current_user.id))
        db.session.commit()
    return "", 204
