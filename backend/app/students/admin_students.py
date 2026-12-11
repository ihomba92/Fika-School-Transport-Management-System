"""The office's Students page and one student's page (Module 2, Part 3):
GET /admin/students and GET /admin/students/{id} (api/openapi.yaml,
Admin · Today). A student's bus is never their own: it comes from the
Schedule (app/students/buses.py, decided 7 Dec 2026)."""

from flask import current_app, request
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet.routes import all_buses, week_rows
from app.fleet.shifts import school_week
from app.fleet.trip_times import NAIROBI, trip_for
from app.logs import log
from app.models import Bus, PlaceKind, Plan, Role, Route, Stage, Student, User
from app.photos import photo_url
from app.security import role_required
from app.students import bp
from app.students.applications import NOT_FOUND
from app.students.buses import bus_of, route_buses
from app.students.listing import (
    ACCEPTED,
    bus_loads,
    filter_conditions,
    list_order,
    page_window,
    school_order,
)
from app.students.placing import (
    PlacementRefused,
    Seats,
    check_run,
    leave_run,
    place_run,
    placement_options,
)
from app.students.routes import active_trips
from app.students.rules import nairobi_day
from app.students.schemas import AssignmentSchema, StudentFiltersSchema, check_runs
from app.terms import not_billed
from app.trips.attendance import absence_json, absence_on, absences_on
from app.trips.today import marks_on, today_json

admin_only = role_required(Role.ADMIN)

IS_APPLICATION = "This child is an application, not a student yet. See New applications."


def student_json(student, trips, routes, buses, on_routes, marks=None, absence=None):
    """The contract's Student. `routes` and `buses` are by id, and
    `on_routes` is `route_buses(today)`, all loaded once for the whole page
    rather than once per student."""
    runs = student.plan.runs
    bus_ids = {run: bus_of(student, run, trips, on_routes) for run in ("morning", "evening")}

    def trip(run):
        return trip_for(trips, run, student.grade) if run in runs else None

    def route(route_id):
        found = routes.get(route_id)
        return {"id": found.id, "name": found.name} if found else None

    def bus(bus_id):
        found = buses.get(bus_id)
        return found.to_dict() if found else None

    pickup = student.place(PlaceKind.PICKUP)
    dropoff = student.place(PlaceKind.DROPOFF)
    found = {
        "id": student.id,
        "name": student.name,
        "grade": student.grade,
        "photoUrl": photo_url(student.photo_key),
        "plan": student.plan.value,
        "guardian": {"name": student.parent.name, "phone": student.parent.phone},
        "pickup": pickup.to_dict() if pickup else None,
        "dropoff": dropoff.to_dict() if dropoff else None,
        "stage": student.stage.value,
        "morningRouteId": student.morning_route_id,
        "morningBusId": bus_ids["morning"],
        "eveningRouteId": student.evening_route_id,
        "eveningBusId": bus_ids["evening"],
        "morningTrip": trip("morning"),
        "eveningTrip": trip("evening"),
        "morningRoute": route(student.morning_route_id),
        "eveningRoute": route(student.evening_route_id),
        "morningBus": bus(bus_ids["morning"]),
        "eveningBus": bus(bus_ids["evening"]),
        "application": {
            "submittedOn": nairobi_day(student.applied_at),
            "decidedOn": nairobi_day(student.decided_at),
        },
        # Module 7 fills in fees and flags (decided 6 Dec 2026).
        "fees": not_billed(),
        "isFlagged": False,
        # Picked up, checked at boarding, dropped off (Module 6).
        "today": today_json(student, marks or {}, absence),
    }
    # The day they first went on a route: a student waiting with one was
    # taken off their route, not newly accepted (Modules 4 and 5, Part 3).
    if student.joined_at is not None:
        found["joinedOn"] = nairobi_day(student.joined_at)
    return found


def nairobi_today():
    return now().astimezone(NAIROBI).date()


def riders(trips, on_routes):
    """Every student on a route with the bus they board on each run:
    [(student, morning bus id, evening bus id)]."""
    students = db.session.scalars(
        db.select(Student)
        .where(Student.stage == Stage.ON_ROUTE)
        .options(selectinload(Student.places))
    ).all()
    return [
        (s, bus_of(s, "morning", trips, on_routes), bus_of(s, "evening", trips, on_routes))
        for s in students
    ]


def by_id(model):
    return {row.id: row for row in db.session.scalars(db.select(model))}


def accepted_count(*conditions):
    """Students in the list: accepted and placed at least once (Part 4)."""
    query = (
        db.select(func.count())
        .select_from(Student)
        .where(Student.stage.in_(ACCEPTED), Student.joined_at.is_not(None))
    )
    return db.session.scalar(query.where(*conditions))


@bp.get("/admin/students")
@admin_only
def list_students():
    """One page of accepted students matching the filters (FR-2.5)."""
    filters = StudentFiltersSchema().load(request.args.to_dict())
    day = nairobi_today()
    trips, on_routes = active_trips(), route_buses(day)
    matches = (
        db.select(Student)
        .join(User, Student.parent_id == User.id)
        .where(*filter_conditions(filters))
    )
    matching = db.session.scalar(db.select(func.count()).select_from(matches.subquery()))
    offset, _ = page_window(filters["page"], filters["perPage"], matching)
    students = db.session.scalars(
        matches.options(selectinload(Student.places), selectinload(Student.parent))
        .order_by(*list_order())
        .offset(offset)
        .limit(filters["perPage"])
    ).all()

    routes, buses = by_id(Route), by_id(Bus)
    ids = [s.id for s in students]
    marks, absences = marks_on(day, ids), absences_on(day, ids)
    plans = dict(
        db.session.execute(
            db.select(Student.plan, func.count())
            .where(Student.stage.in_(ACCEPTED), Student.joined_at.is_not(None))
            .group_by(Student.plan)
        ).all()
    )
    grades = db.session.scalars(
        db.select(Student.grade)
        .where(Student.stage.in_(ACCEPTED), Student.joined_at.is_not(None))
        .distinct()
    ).all()
    return {
        "students": [
            student_json(
                s, trips, routes, buses, on_routes, marks.get(s.id, {}), absences.get(s.id)
            )
            for s in students
        ],
        "matching": matching,
        "total": accepted_count(),
        "counts": {
            "onRoute": accepted_count(Student.stage == Stage.ON_ROUTE),
            "needsRoute": accepted_count(Student.stage == Stage.NEEDS_ROUTE),
            # Applications to decide, and accepted children waiting on their card.
            "applications": db.session.scalar(
                db.select(func.count())
                .select_from(Student)
                .where(
                    (Student.stage == Stage.APPLIED)
                    | ((Student.stage == Stage.NEEDS_ROUTE) & Student.joined_at.is_(None))
                )
            ),
            "flagged": 0,  # Module 7
            "plans": {plan.value: plans.get(plan, 0) for plan in Plan},
        },
        "grades": school_order(grades),
        "routes": [
            {"id": r.id, "name": r.name}
            for r in sorted(routes.values(), key=lambda r: r.name.lower())
        ],
    }


@bp.get("/admin/students/<student_id>")
@admin_only
def get_student(student_id):
    """One student, with every route and bus they could be put on, and this
    week's shifts so the page can warn when a bus isn't usually on a route."""
    student = db.session.get(Student, student_id)
    if student is None:
        raise ApiError(404, "NOT_FOUND", NOT_FOUND)
    if student.stage not in ACCEPTED:
        raise ApiError(409, "IS_APPLICATION", IS_APPLICATION)

    trips, routes, buses = active_trips(), by_id(Route), by_id(Bus)
    today = nairobi_today()
    on_routes = route_buses(today)
    loads = bus_loads(
        [(s.grade, s.plan, morning, evening) for s, morning, evening in riders(trips, on_routes)],
        trips,
    )
    week = school_week(today)
    ordered_buses = all_buses()
    runs = student.plan.runs
    return {
        "student": student_json(
            student,
            trips,
            routes,
            buses,
            on_routes,
            marks_on(today, [student.id]).get(student.id, {}),
            absence_on(today, student.id),
        ),
        "today": {
            "date": today.isoformat(),
            # Today's absence (Module 6, Part 1); the ride comes in Part 2.
            "absence": absence_json(absence_on(today, student.id)),
            "ride": None,
            "trips": {
                run: trip_for(trips, run, student.grade) if run in runs else None
                for run in ("morning", "evening")
            },
        },
        "routeOptions": [
            {"id": r.id, "name": r.name}
            for r in sorted(routes.values(), key=lambda r: r.name.lower())
        ],
        "busOptions": [
            {"id": b.id, "number": b.number, "seats": b.seats, "load": loads.get(b.id, {})}
            for b in ordered_buses
        ],
        "week": [day.isoformat() for day in week],
        "shifts": week_rows(week, trips, ordered_buses),
        "officePhone": current_app.config["OFFICE_PHONE"],
    }


# ── Putting a student on a route (Part 4) ─────────────────────────────────

NOT_ACCEPTED = "Accept the application first."


def accepted_or_409(student_id, lock=False):
    query = db.select(Student).where(Student.id == student_id)
    student = db.session.scalar(query.with_for_update() if lock else query)
    if student is None:
        raise ApiError(404, "NOT_FOUND", NOT_FOUND)
    if student.stage not in ACCEPTED:
        raise ApiError(409, "NOT_ACCEPTED", NOT_ACCEPTED)
    return student


def seats_today():
    trips, on_routes = active_trips(), route_buses(nairobi_today())
    return Seats(trips, nairobi_today(), riders(trips, on_routes))


@bp.get("/admin/students/<student_id>/placement")
@admin_only
def get_placement(student_id):
    """The route choices for an accepted child, nearest first, for the
    application card and the student's page (decided 7 Dec 2026)."""
    student = accepted_or_409(student_id)
    seats = seats_today()
    return {"runs": placement_options(student, seats.trips, seats)}


@bp.put("/admin/students/<student_id>/assignment")
@admin_only
def assign_student(student_id):
    """Puts the child on a route for each run of their plan: their pins
    become stops, shared or new; stops they leave go if nobody uses them.
    The first time, they join Students (Part 4)."""
    student = accepted_or_409(student_id, lock=True)
    choice = check_runs(student.plan, AssignmentSchema().load(request.get_json(silent=True) or {}))
    seats = seats_today()
    routes = {}
    for run, route_id in choice.items():
        if route_id is None:
            continue
        route = db.session.get(Route, route_id)
        if route is None:
            raise ApiError(404, "NOT_FOUND", "We could not find that route.")
        routes[run] = route
        try:
            check_run(student, run, route, trip_for(seats.trips, run, student.grade), seats)
        except PlacementRefused as refused:
            raise ApiError(409, refused.code, refused.message) from None

    first_time = student.joined_at is None
    # On a route first, so no row is ever written with a route but not on
    # one (the check route_only_when_on_route): placing a run can flush.
    student.place_on_route(now())
    for run in ("morning", "evening"):
        if run in routes:
            place_run(student, run, routes[run])
        else:
            leave_run(student, run)
    db.session.commit()
    # Module 8 tells the parent; until then it is a log line.
    log.info(
        "student.placed",
        student_id=student.id,
        routes={run: route.id for run, route in routes.items()},
        first_time=first_time,
    )
    trips = active_trips()
    return student_json(student, trips, by_id(Route), by_id(Bus), route_buses(nairobi_today()))
