"""The Admin · Fleet endpoints. Part 1: trip times. Part 2: buses and drivers.
Part 3: routes and stops.

Each follows api/openapi.yaml: paths, bodies, status codes, error codes and
the messages the screens show (the same as the front end's mock server,
src/mocks/fleet.js).
"""

import secrets
from datetime import time as datetime_time

from flask import current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

from app.auth.email_links import send_driver_welcome_email
from app.auth.routes import body
from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet import bp
from app.fleet.buses import bus_id, next_bus_number
from app.fleet.route_rules import free_bus_suggestion, route_fit, run_stops, times_trip
from app.fleet.schemas import BusSchema, DriverSchema, RouteSchema, TripTimeSchema
from app.fleet.trip_times import NAIROBI, check_trip_times, current_trip, sort_trips
from app.logs import log
from app.models import Bus, DriverProfile, Role, Route, Stop, TripTime, User
from app.models.fleet import school_stop
from app.photos import photo_url, store_photo
from app.security import role_required

admin_only = role_required(Role.ADMIN)

# ── Trip times ────────────────────────────────────────────────────────────


def active_trip_times():
    """Every trip time that hasn't been removed."""
    return db.session.scalars(db.select(TripTime).where(TripTime.removed_at.is_(None))).all()


def trip_time_or_404(trip_id):
    trip = db.session.get(TripTime, trip_id)
    if trip is None or trip.removed_at is not None:
        raise ApiError(404, "NOT_FOUND", "We could not find that trip time.")
    return trip


def check_against_the_others(trip_id, values):
    """409 GRADES_OVERLAP if the saved list would give a grade two pickups
    (or two drop-offs). Checked on the whole list, as the front end does."""
    proposed = {
        "id": trip_id,
        "name": values["name"],
        "run": values["run"].value,
        "time": values["starts_at"].strftime("%H:%M"),
        "firstGrade": values["first_grade"],
        "lastGrade": values["last_grade"],
    }
    others = [t.to_dict() for t in active_trip_times() if t.id != trip_id]
    error = check_trip_times([*others, proposed])["errors"].get(trip_id)
    if error:
        raise ApiError(409, "GRADES_OVERLAP", error)


@bp.get("/trip-times")
@admin_only
def list_trip_times():
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    return {
        # Students arrive in Module 2; until then nobody rides.
        "trips": [{**trip, "studentCount": 0} for trip in trips],
        "notes": check_trip_times(trips)["notes"],
    }


@bp.post("/trip-times")
@admin_only
def create_trip_time():
    values = body(TripTimeSchema)
    trip_id = f"trip-{secrets.token_hex(4)}"
    check_against_the_others(trip_id, values)

    trip = TripTime(id=trip_id, **values)
    db.session.add(trip)
    db.session.commit()
    log.info("trip_time.created", trip_id=trip.id)
    return jsonify(trip.to_dict()), 201


@bp.put("/trip-times/<trip_id>")
@admin_only
def update_trip_time(trip_id):
    trip = trip_time_or_404(trip_id)
    values = body(TripTimeSchema)
    check_against_the_others(trip.id, values)
    # A trip time keeps its run: its shifts' buses and students depend on it.
    if values["run"] != trip.run:
        raise ApiError(
            409,
            "RUN_CHANGE",
            "A pickup can’t become a drop-off. Add a new trip time instead.",
        )

    for key, value in values.items():
        setattr(trip, key, value)
    db.session.commit()
    log.info("trip_time.updated", trip_id=trip.id)
    return trip.to_dict()


@bp.delete("/trip-times/<trip_id>")
@admin_only
def delete_trip_time(trip_id):
    trip = trip_time_or_404(trip_id)
    # Hidden, not deleted: finished shifts keep pointing at it (Part 4 also
    # removes its shifts from today on).
    trip.removed_at = now()
    db.session.commit()
    log.info("trip_time.removed", trip_id=trip.id)
    return "", 204


# ── Buses and drivers ─────────────────────────────────────────────────────


def driver_json(user):
    """The contract's Driver, with the email (admin views only)."""
    profile = user.driver_profile
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "licence": profile.licence,
        "photoUrl": photo_url(profile.photo_key),
    }


@bp.post("/buses")
@admin_only
def create_bus():
    values = body(BusSchema)
    taken = db.session.scalar(db.select(Bus).where(Bus.plate == values["plate"]))
    if taken:
        raise ApiError(
            409, "PLATE_TAKEN", f"{values['plate']} is already on the list as {taken.number}."
        )

    number = next_bus_number(db.session.scalars(db.select(Bus.number)).all())
    bus = Bus(id=bus_id(number), number=number, **values)
    db.session.add(bus)
    db.session.commit()
    log.info("bus.created", bus_id=bus.id)
    return jsonify(bus.to_dict()), 201


@bp.post("/drivers")
@admin_only
def create_driver():
    # A form, not JSON: it carries the photo.
    values = DriverSchema().load({**request.form.to_dict(), "photo": request.files.get("photo")})
    existing = db.session.scalar(db.select(User).where(User.email == values["email"]))
    if existing:
        message = (
            "A driver with this email already exists."
            if existing.role == Role.DRIVER
            else "An account with this email already exists."
        )
        raise ApiError(409, "EMAIL_TAKEN", message)

    # No password yet: the driver chooses one from the emailed link, which
    # also confirms the address (decided 1 Dec 2026, instead of a temporary
    # password).
    user = User(
        role=Role.DRIVER, name=values["full_name"], email=values["email"], phone=values["phone"]
    )
    user.driver_profile = DriverProfile(
        licence=values["licence"], photo_key=store_photo(values["photo"], "drivers")
    )
    db.session.add(user)
    db.session.flush()  # gives the user an id for the email link
    send_driver_welcome_email(user)
    db.session.commit()
    log.info("driver.created", driver_id=str(user.id))
    return jsonify(driver_json(user)), 201


@bp.get("/fleet")
@admin_only
def get_fleet():
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    today = now().astimezone(NAIROBI).date().isoformat()
    buses = db.session.scalars(db.select(Bus).order_by(Bus.number)).all()
    drivers = db.session.scalars(
        db.select(User)
        .join(DriverProfile)
        .where(User.role == Role.DRIVER, User.is_active.is_(True))
        .order_by(User.name)
    ).all()
    # Until the schedule exists (Part 4) nobody is on a shift, and until
    # students exist (Module 2) every bus carries 0 on each trip time.
    return {
        "shift": {"date": today, "trip": current_trip(trips, now())},
        "trips": trips,
        "buses": [
            {
                **bus.to_dict(),
                "load": {trip["id"]: 0 for trip in trips},
                "now": {"driver": None, "route": None},
            }
            for bus in buses
        ],
        "drivers": [{**driver_json(user), "now": None} for user in drivers],
    }


# ── Routes and stops ──────────────────────────────────────────────────────


def students_at_stop(stop_id):
    """How many students are picked up or dropped off at a stop.

    Always 0 until students exist (Module 2), which replaces this with a
    count. It already guards removing a stop (STOP_IN_USE) and fills the
    editor's studentCount, so neither changes then.
    """
    return 0


def route_or_404(route_id):
    route = db.session.get(Route, route_id)
    if route is None:
        raise ApiError(404, "NOT_FOUND", "We could not find that route.")
    return route


def the_school():
    """Where every route ends, for the editor's map."""
    return {
        "name": current_app.config["SCHOOL_NAME"],
        "position": current_app.config["SCHOOL_POSITION"],
    }


def name_taken(name, route_id=None):
    query = db.select(Route.id).where(db.func.lower(Route.name) == name.lower())
    if route_id:
        query = query.where(Route.id != route_id)
    return db.session.scalar(query) is not None


def name_taken_error(name):
    return ApiError(409, "ROUTE_NAME_TAKEN", f"There is already a route called {name}.")


@bp.get("/routes")
@admin_only
def list_routes():
    """Every route for the shift on now, with its buses, fit and stops (FR-3.10)."""
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    trip = current_trip(trips, now())
    shown = times_trip(trips, trip)
    # Until the schedule exists (Part 4) no bus is on a route, so every bus
    # is free; until students exist (Module 2) nobody rides.
    free_buses = [b.to_dict() for b in db.session.scalars(db.select(Bus).order_by(Bus.number))]
    routes = []
    for route in db.session.scalars(db.select(Route).order_by(Route.name)):
        on_route = []
        seats = None
        load = {t["id"]: 0 for t in trips}
        fit = route_fit({trip["id"]: load[trip["id"]]} if trip else {}, seats)
        stops = route.to_dict()["stops"]
        if shown:
            stops = run_stops({"stops": stops}, shown)
        routes.append(
            {
                "id": route.id,
                "name": route.name,
                "buses": on_route,
                "seats": seats,
                "load": load,
                "fit": fit,
                "studentCount": 0,
                "suggestion": free_bus_suggestion(fit, seats, len(on_route), free_buses),
                "stops": [{**stop, "riders": []} for stop in stops],
                "withoutStop": 0,
            }
        )
    return {
        "shift": {"date": now().astimezone(NAIROBI).date().isoformat(), "trip": trip},
        "timesTrip": shown,
        "routes": routes,
        "freeBuses": free_buses,
    }


# Declared before /routes/<route_id>, so "new" isn't read as a route id.
@bp.get("/routes/new")
@admin_only
def new_route():
    """A blank route for the editor: one starting stop, and the school."""
    return {
        "name": "",
        "stops": [
            {"name": "", "time": "06:15", "position": None, "studentCount": 0},
            {**school_stop(datetime_time(7, 30)), "studentCount": 0},
        ],
        "school": the_school(),
    }


@bp.get("/routes/<route_id>")
@admin_only
def get_route(route_id):
    """One route for the editor, with how many students use each stop: a
    stop with students can't be removed."""
    route = route_or_404(route_id).to_dict()
    return {
        **route,
        "stops": [
            {**stop, "studentCount": students_at_stop(stop["id"])} for stop in route["stops"]
        ],
        "school": the_school(),
    }


def check_removed_stops(route, sent):
    """409 STOP_IN_USE if a stop that students use would disappear. Run
    before changing anything, so a refused save leaves the route as it was."""
    sent_ids = {stop["id"] for stop in sent}
    removed = [stop for stop in route.stops if stop.id not in sent_ids]
    in_use = next((stop for stop in removed if students_at_stop(stop.id)), None)
    if in_use:
        raise ApiError(
            409,
            "STOP_IN_USE",
            f"Students are picked up at {in_use.name}. "
            "Move them to another stop before removing it.",
        )


def save_stops(route, sent):
    """Stops sent with the id of one of this route's stops are kept and
    changed; the others are new; this route's stops not sent are removed."""
    existing = {stop.id: stop for stop in route.stops}
    stops = []
    for index, values in enumerate(sent):
        # pop: an id sent twice keeps the stop once; the copy becomes new.
        stop = existing.pop(values["id"], None) or Stop(id=f"{route.id}-{secrets.token_hex(4)}")
        stop.position = index
        stop.name = values["name"]
        stop.landmark = values["landmark"]
        stop.latitude, stop.longitude = values["position"]
        stop.arrives_at = values["arrives_at"]
        stops.append(stop)
    route.stops = stops  # delete-orphan removes the stops left out


def commit_route(name):
    try:
        db.session.commit()
    except IntegrityError:
        # Another admin saved the same name a moment ago.
        db.session.rollback()
        raise name_taken_error(name) from None


@bp.post("/routes")
@admin_only
def create_route():
    values = body(RouteSchema)
    if name_taken(values["name"]):
        raise name_taken_error(values["name"])

    route = Route(
        id=f"route-{secrets.token_hex(4)}", name=values["name"], school_time=values["school_time"]
    )
    save_stops(route, values["stops"])
    db.session.add(route)
    commit_route(values["name"])
    log.info("route.created", route_id=route.id, stops=len(route.stops))
    return jsonify(route.to_dict()), 201


@bp.put("/routes/<route_id>")
@admin_only
def update_route(route_id):
    route = route_or_404(route_id)
    values = body(RouteSchema)
    if name_taken(values["name"], route.id):
        raise name_taken_error(values["name"])
    check_removed_stops(route, values["stops"])

    route.name = values["name"]
    route.school_time = values["school_time"]
    save_stops(route, values["stops"])
    commit_route(values["name"])
    log.info("route.updated", route_id=route.id, stops=len(route.stops))
    return route.to_dict()
