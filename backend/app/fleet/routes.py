"""The Admin · Fleet endpoints. Part 1: trip times.

Each follows api/openapi.yaml: paths, bodies, status codes, error codes and
the messages the screens show (the same as the front end's mock server,
src/mocks/fleet.js).
"""

import secrets

from flask import jsonify

from app.auth.routes import body
from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet import bp
from app.fleet.schemas import TripTimeSchema
from app.fleet.trip_times import check_trip_times, sort_trips
from app.logs import log
from app.models import Role, TripTime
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
