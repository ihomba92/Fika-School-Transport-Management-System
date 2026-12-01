"""The Admin · Fleet endpoints. Part 1: trip times. Part 2: buses and drivers.

Each follows api/openapi.yaml: paths, bodies, status codes, error codes and
the messages the screens show (the same as the front end's mock server,
src/mocks/fleet.js).
"""

import secrets

from flask import jsonify, request

from app.auth.email_links import send_driver_welcome_email
from app.auth.routes import body
from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet import bp
from app.fleet.buses import bus_id, next_bus_number
from app.fleet.schemas import BusSchema, DriverSchema, TripTimeSchema
from app.fleet.trip_times import NAIROBI, check_trip_times, current_trip, sort_trips
from app.logs import log
from app.models import Bus, DriverProfile, Role, TripTime, User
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
