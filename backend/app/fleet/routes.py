"""The Admin · Fleet endpoints. Part 1: trip times. Part 2: buses and drivers.
Part 3: routes and stops. Part 4: the schedule.

Each follows api/openapi.yaml: paths, bodies, status codes, error codes and
the messages the screens show (the same as the front end's mock server,
src/mocks/fleet.js).
"""

import secrets
import uuid
from datetime import date
from datetime import time as datetime_time

from flask import current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

from app import routing  # called at request time: app.routing uses app.fleet too
from app.auth.email_links import send_driver_welcome_email
from app.auth.routes import body
from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet import bp
from app.fleet.buses import bus_id, next_bus_number
from app.fleet.riders import (
    bus_loads,
    load_of,
    route_load,
    stop_riders,
    trip_counts,
    with_riders,
)
from app.fleet.route_rules import free_bus_suggestion, route_fit, run_stops, times_trip
from app.fleet.schemas import BusSchema, DriverSchema, RouteSchema, ShiftSchema, TripTimeSchema
from app.fleet.shifts import check_shift, is_past_shift, school_week
from app.fleet.trip_times import NAIROBI, check_trip_times, current_trip, sort_trips, trip_for
from app.logs import log
from app.models import Bus, DriverProfile, Role, Route, Shift, Stop, TripTime, User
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


# ── Who rides (Modules 4 and 5, Part 2) ───────────────────────────────────


def riders_and_buses(day):
    """Every student on a route as a rider (app/fleet/riders.py), and the bus
    on each route stretch on `day`: {(route id, stretch, trip id): bus id}.
    Imported here because Students build on Fleet."""
    from app.students.buses import on_route_riders, route_buses

    return on_route_riders(), route_buses(day)


@bp.get("/trip-times")
@admin_only
def list_trip_times():
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    riders, _ = riders_and_buses(nairobi_today())
    counts = trip_counts(riders, trips)
    return {
        "trips": [{**trip, "studentCount": counts[trip["id"]]} for trip in trips],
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


# ── The shift on now ──────────────────────────────────────────────────────


def nairobi_today():
    return now().astimezone(NAIROBI).date()


def all_buses():
    return db.session.scalars(db.select(Bus).order_by(Bus.number)).all()


def active_drivers():
    return db.session.scalars(
        db.select(User)
        .join(DriverProfile)
        .where(User.role == Role.DRIVER, User.is_active.is_(True))
        .order_by(User.name)
    ).all()


def shift_on_now(trips):
    """(today, the trip on now, today's saved rows for it). Drivers & buses
    and Routes show who is out from these rows."""
    today = nairobi_today()
    trip = current_trip(trips, now())
    rows = []
    if trip:
        rows = db.session.scalars(
            db.select(Shift).where(Shift.date == today, Shift.trip_id == trip["id"])
        ).all()
    return today, trip, rows


def route_ref(route):
    return {"id": route.id, "name": route.name} if route else None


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
    """Every bus and driver, with what each does in the shift on now."""
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    today, trip, rows = shift_on_now(trips)
    row_of_bus = {row.bus_id: row for row in rows}
    row_of_driver = {row.driver_id: row for row in rows if row.driver_id}
    buses = {bus.id: bus for bus in all_buses()}
    drivers = active_drivers()
    driver_by_id = {user.id: user for user in drivers}
    routes = {route.id: route for route in db.session.scalars(db.select(Route))}

    def bus_now(bus):
        row = row_of_bus.get(bus.id)
        driver = driver_by_id.get(row.driver_id) if row else None
        return {
            "driver": driver_json(driver) if driver else None,
            "route": route_ref(routes.get(row.route_id)) if row else None,
        }

    def driver_now(user):
        row = row_of_driver.get(user.id)
        if row is None:
            return None
        return {"bus": buses[row.bus_id].to_dict(), "route": route_ref(routes.get(row.route_id))}

    # Each child counts on the bus the Schedule has on their route and
    # stretch, on today's rows or the route's usual bus.
    riders, on_routes = riders_and_buses(today)
    loads = bus_loads(riders, trips, on_routes)
    return {
        "shift": {"date": today.isoformat(), "trip": trip},
        "trips": trips,
        "buses": [
            {**bus.to_dict(), "load": load_of(loads, bus.id, trips), "now": bus_now(bus)}
            for bus in buses.values()
        ],
        "drivers": [{**driver_json(user), "now": driver_now(user)} for user in drivers],
    }


# ── Routes and stops ──────────────────────────────────────────────────────


def students_at_stop(stop_id):
    """How many children's pickup or drop-off places use a stop. Guards
    removing a stop (STOP_IN_USE) and fills the editor's studentCount."""
    from app.models import Place  # Students: imported here to keep Fleet first

    return db.session.scalar(
        db.select(db.func.count()).select_from(Place).where(Place.stop_id == stop_id)
    )


def route_stretches(route):
    """{id, name, stretches}: how many stretches the route is split into."""
    stretches = max((stop.stretch for stop in route.stops), default=1)
    return {"id": route.id, "name": route.name, "stretches": stretches}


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
    today, trip, rows = shift_on_now(trips)
    shown = times_trip(trips, trip)
    buses = {bus.id: bus for bus in all_buses()}
    drivers = {user.id: user for user in active_drivers()}
    # A bus with no route in this shift (or no row at all) is free.
    on_a_route = {row.bus_id for row in rows if row.route_id}
    free_buses = [bus.to_dict() for bus in buses.values() if bus.id not in on_a_route]

    riders, _ = riders_and_buses(today)

    def on_stretch(route_id, stretch):
        """Children on one stretch of a route on the trip on now."""
        return route_load(riders, route_id, [trip], stretch)[trip["id"]] if trip else 0

    routes = []
    for route in db.session.scalars(db.select(Route).order_by(Route.name)):
        on_route = [
            {
                "bus": buses[row.bus_id].to_dict(),
                "driver": driver_json(drivers[row.driver_id]) if row.driver_id in drivers else None,
                "students": on_stretch(route.id, row.stretch),
            }
            for row in sorted(rows, key=lambda r: r.bus_id)
            if row.route_id == route.id
        ]
        seats = sum(b["bus"]["seats"] for b in on_route) if on_route else None
        load = route_load(riders, route.id, trips)
        mine = [r for r in riders if on_this_route(r, route.id)]
        # Who gets on (pickup) or off (drop-off) at each stop on the trip on now.
        at_stop = stop_riders(mine, route.id, trip)[0] if trip else {}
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
                "studentCount": len(mine),
                "suggestion": free_bus_suggestion(fit, seats, len(on_route), free_buses),
                "stops": with_riders(stops, at_stop),
                "withoutStop": sum(1 for r in mine if without_stop(r, route.id)),
                # The road from the first stop to the school (Module 5).
                **({"line": route.road_line} if route.road_line else {}),
            }
        )
    return {
        "shift": {"date": today.isoformat(), "trip": trip},
        "timesTrip": shown,
        "routes": routes,
        "freeBuses": free_buses,
    }


def on_this_route(rider, route_id):
    """On the route for the morning, the evening or both."""
    return any((rider[run] or {}).get("routeId") == route_id for run in ("morning", "evening"))


def without_stop(rider, route_id):
    """On the route on a run whose pin has no stop yet."""
    return any(
        (rider[run] or {}).get("routeId") == route_id and not rider[run].get("stopId")
        for run in ("morning", "evening")
    )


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


STORED_START_TIME = datetime_time(6, 0)  # routing.STORED_START, until timed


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
        if stop.arrives_at is None:
            stop.arrives_at = STORED_START_TIME  # timed by refresh_road
        if values.get("stretch"):
            stop.stretch = values["stretch"]
        elif stop.stretch is None:
            stop.stretch = 1
        stops.append(stop)
    route.stops = stops  # delete-orphan removes the stops left out
    # Every stop's time, and the arrival at school, come from the road
    # (decided 9 Dec 2026).
    routing.refresh_road(route)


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
        id=f"route-{secrets.token_hex(4)}", name=values["name"], school_time=STORED_START_TIME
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
    save_stops(route, values["stops"])
    commit_route(values["name"])
    log.info("route.updated", route_id=route.id, stops=len(route.stops))
    return route.to_dict()


# ── The schedule ──────────────────────────────────────────────────────────


def parse_day(value, message):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ApiError(404, "NOT_FOUND", message) from None


def week_rows(week, trips, buses):
    """Every bus's row in every shift of the week: the saved row, or an empty
    one (no driver, no route)."""
    saved = {
        (row.date, row.trip_id, row.bus_id): row.to_dict()
        for row in db.session.scalars(db.select(Shift).where(Shift.date.in_(week)))
    }
    return [
        saved.get((day, trip["id"], bus.id))
        # stretch is set here: a row never saved has no default from the database.
        or Shift(date=day, trip_id=trip["id"], bus_id=bus.id, stretch=1).to_dict()
        for day in week
        for trip in trips
        for bus in buses
    ]


@bp.get("/schedule")
@admin_only
def get_schedule():
    """A school week of shifts, and what the screen needs to check them (FR-3.11)."""
    week_of = request.args.get("weekOf")
    today = nairobi_today()
    week = school_week(parse_day(week_of, "We could not find that week.") if week_of else today)
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    buses = all_buses()
    _, trip, current_rows = shift_on_now(trips)
    moment = now()
    return {
        "week": [day.isoformat() for day in week],
        "today": today.isoformat(),
        "current": {
            "date": today.isoformat(),
            "trip": trip,
            "rows": [row.to_dict() for row in current_rows],
        },
        "trips": trips,
        "shifts": week_rows(week, trips, buses),
        "past": {
            f"{day.isoformat()}-{t['id']}": is_past_shift(day, t, trips, moment)
            for day in week
            for t in trips
        },
        "buses": [bus.to_dict() for bus in buses],
        "drivers": [
            {"id": str(u.id), "name": u.name, "photoUrl": driver_json(u)["photoUrl"]}
            for u in active_drivers()
        ],
        # Each route with how many stretches it is split into (decided 7 Dec 2026).
        "routes": [
            route_stretches(r) for r in db.session.scalars(db.select(Route).order_by(Route.name))
        ],
        # Each student's route and stretch per run, so the screen counts a
        # bus's riders from the route and stretch its row runs.
        "students": schedule_students(trips, today),
    }


def schedule_students(trips, day):
    """The Schedule's students (decided 9 Dec 2026): route and stretch per
    run, and the bus they would board on `day` as the Schedule stands."""
    riders, on_routes = riders_and_buses(day)

    def entry(rider):
        found = {"id": rider["id"], "grade": rider["grade"]}
        for run in ("morning", "evening"):
            seat = rider[run]
            trip = trip_for(trips, run, rider["grade"]) if seat else None
            found[f"{run}RouteId"] = seat["routeId"] if seat else None
            found[f"{run}Stretch"] = seat["stretch"] if seat else None
            found[f"{run}BusId"] = (
                on_routes.get((seat["routeId"], seat["stretch"], trip["id"])) if trip else None
            )
        return found

    return [entry(r) for r in riders]


def shift_trip_or_404(trip_id):
    trip = trip_time_or_404(trip_id)
    return trip.to_dict()


def driver_or_none(driver_id):
    """The active driver with this id, or None if there is no such driver."""
    try:
        user_id = uuid.UUID(driver_id)
    except ValueError:
        return None
    user = db.session.get(User, user_id)
    if user is None or user.role != Role.DRIVER or not user.is_active or not user.driver_profile:
        return None
    return user


@bp.put("/schedule/<day>/<trip_id>")
@admin_only
def save_shift(day, trip_id):
    """Replaces one shift's rows. Any shift that hasn't finished can change,
    including the one running now; drivers and parents see it next time
    their screen loads."""
    trip = shift_trip_or_404(trip_id)
    day = parse_day(day, "We could not find that shift.")
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    if is_past_shift(day, trip, trips, now()):
        raise ApiError(
            409, "SHIFT_FINISHED", "That shift has finished, so it can no longer be changed."
        )
    values = body(ShiftSchema)

    buses = {bus.id: bus for bus in all_buses()}
    drivers = {}
    for row in values["rows"]:
        if row["bus_id"] not in buses:
            raise ApiError(404, "NOT_FOUND", "Unknown bus.")
        if row["driver_id"]:
            driver = driver_or_none(row["driver_id"])
            if driver is None:
                raise ApiError(404, "NOT_FOUND", "Unknown driver.")
            drivers[row["driver_id"]] = driver
        if row["route_id"] and db.session.get(Route, row["route_id"]) is None:
            raise ApiError(404, "NOT_FOUND", "Unknown route.")

    rows = [
        {
            "busId": r["bus_id"],
            "driverId": r["driver_id"],
            "routeId": r["route_id"],
            "stretch": r["stretch"],
        }
        for r in values["rows"]
    ]
    errors = check_shift(
        rows,
        trip,
        [bus.to_dict() for bus in buses.values()],
        [{"id": key, "name": user.name} for key, user in drivers.items()],
        [route_stretches(route) for route in db.session.scalars(db.select(Route))],
        [],  # student notes are the Schedule screen's; they never refuse a save
    )["errors"]
    if errors:
        raise ApiError(409, "SHIFT_INVALID", next(iter(errors.values())))

    db.session.execute(db.delete(Shift).where(Shift.date == day, Shift.trip_id == trip["id"]))
    for r in values["rows"]:
        db.session.add(
            Shift(
                date=day,
                trip_id=trip["id"],
                bus_id=r["bus_id"],
                driver_id=drivers[r["driver_id"]].id if r["driver_id"] else None,
                route_id=r["route_id"],
                stretch=r["stretch"] if r["route_id"] else 1,
            )
        )
    db.session.commit()
    log.info("shift.saved", date=day.isoformat(), trip_id=trip["id"], rows=len(values["rows"]))
    return "", 204


@bp.post("/schedule/<day>/<trip_id>/copy")
@admin_only
def copy_shift_to_rest_of_week(day, trip_id):
    """Copies a shift to the same trip time on the later days of its week,
    replacing what they had. Days whose shift has finished are skipped."""
    trip = shift_trip_or_404(trip_id)
    day = parse_day(day, "We could not find that shift.")
    trips = sort_trips([t.to_dict() for t in active_trip_times()])
    moment = now()
    later = [d for d in school_week(day) if d > day and not is_past_shift(d, trip, trips, moment)]

    source = db.session.scalars(
        db.select(Shift).where(Shift.date == day, Shift.trip_id == trip["id"])
    ).all()
    if later:
        db.session.execute(
            db.delete(Shift).where(Shift.date.in_(later), Shift.trip_id == trip["id"])
        )
    for to_day in later:
        for row in source:
            db.session.add(
                Shift(
                    date=to_day,
                    trip_id=row.trip_id,
                    bus_id=row.bus_id,
                    driver_id=row.driver_id,
                    route_id=row.route_id,
                    stretch=row.stretch,
                )
            )
    db.session.commit()
    log.info("shift.copied", date=day.isoformat(), trip_id=trip["id"], days=len(later))
    return jsonify([d.isoformat() for d in later])
