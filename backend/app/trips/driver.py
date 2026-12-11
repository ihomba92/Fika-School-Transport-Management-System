"""The driver's day (Module 6, Part 1): today's trips, the running trip,
start, marks, the boarding check, end and the driver's profile
(api/openapi.yaml, Driver). The rules are in rules.py; this module reads
and writes rows."""

from flask import Blueprint, current_app, request
from flask_jwt_extended import current_user
from sqlalchemy.orm import selectinload

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet.trip_times import NAIROBI
from app.logs import log
from app.models import (
    Bus,
    Mark,
    MarkStep,
    PlaceKind,
    Role,
    Route,
    Shift,
    Student,
    Trip,
    TripPosition,
    TripRunning,
    latest_position,
    start_trip,
    trip_for_row,
    trip_key,
)
from app.photos import photo_url
from app.security import role_required
from app.students.buses import on_route_riders
from app.students.routes import active_trips
from app.trips import attendance
from app.trips.live import keep_position
from app.trips.rules import (
    absent_reason,
    at_nairobi,
    boarding_check,
    dropoff_marks,
    ends_at,
    iso,
    timed_stops,
    trip_run,
    trip_status,
    trip_stops,
    trip_students,
)
from app.trips.schemas import (
    BoardingMarkSchema,
    DriverPhoneSchema,
    PositionSchema,
    StopMarkSchema,
    check_mark_for_kind,
)

bp = Blueprint("trips", __name__, url_prefix="/api/v1")
driver_only = role_required(Role.DRIVER)

NOT_FOUND = "We could not find that trip."
PLACE_OF_RUN = {"morning": PlaceKind.PICKUP, "evening": PlaceKind.DROPOFF}


def today():
    return now().astimezone(NAIROBI).date()


def refuse(code, message):
    raise ApiError(409, code, message)


# ── Reading a driver's trips ──────────────────────────────────────────────


def driver_rows(driver_id, day):
    """The driver's shift rows on `day` with a route: their trips."""
    return db.session.scalars(
        db.select(Shift).where(
            Shift.date == day, Shift.driver_id == driver_id, Shift.route_id.is_not(None)
        )
    ).all()


def record_of(day, trip_time_id, bus_id):
    return db.session.scalar(
        db.select(Trip)
        .where(Trip.date == day, Trip.trip_time_id == trip_time_id, Trip.bus_id == bus_id)
        .options(selectinload(Trip.marks))
    )


def running_trip(driver_id):
    return db.session.scalar(
        db.select(Trip).where(
            Trip.driver_id == driver_id, Trip.started_at.is_not(None), Trip.ended_at.is_(None)
        )
    )


def rider_json(student, route_id):
    """The contract's Rider, without its mark."""
    parent = student.parent

    def stop_of(run):
        place = student.place(PLACE_OF_RUN[run])
        on_route = getattr(student, f"{run}_route_id") == route_id
        return place.stop_id if on_route and place is not None else None

    return {
        "id": student.id,
        "name": student.name,
        "grade": student.grade,
        "photoUrl": photo_url(student.photo_key),
        "guardian": {"name": parent.name, "phone": parent.phone},
        "morningStopId": stop_of("morning"),
        "eveningStopId": stop_of("evening"),
    }


class TripView:
    """One trip of one shift row, worked out from the rows (the contract's
    DriverTrip). A started trip shows the route and stretch it started with."""

    def __init__(self, row, trips_by_id, riders, record=None):
        self.row, self.record = row, record
        self.day = row.date
        self.trip_time = trips_by_id[row.trip_id]
        self.kind = self.trip_time["run"]
        self.route_id = record.route_id if record and record.started_at else row.route_id
        self.stretch = record.stretch if record and record.started_at else row.stretch
        self.route = db.session.get(Route, self.route_id)
        self.key = trip_key(row.date, row.trip_id, row.bus_id)
        self.bus = db.session.get(Bus, row.bus_id)

        on_trip = trip_students(riders, self.route_id, self.trip_time, self.stretch)
        self.student_ids = {r["id"] for r in on_trip}
        students = (
            db.session.scalars(
                db.select(Student)
                .where(Student.id.in_(self.student_ids))
                .options(selectinload(Student.places))
            ).all()
            if self.student_ids
            else []
        )
        self.riders = sorted(
            (rider_json(s, self.route_id) for s in students),
            key=lambda r: (r["name"].lower(), r["id"]),
        )
        self.route_dict = self.route.to_dict()
        stops = trip_stops(self.route_dict, self.trip_time, riders, self.stretch)
        started_at = record.started_at if record else None
        # On the trip time (the office's delay is measured against these),
        # and forward from Start (the driver drives by these).
        self.planned = timed_stops(stops, self.day)
        self.stops = timed_stops(stops, self.day, started_at)

    def marks(self, step):
        found = {}
        for mark in self.record.marks if self.record else []:
            if mark.step == step and mark.student_id in self.student_ids:
                found[mark.student_id] = {"mark": mark.mark.value, "at": iso(mark.marked_at)}
        return found

    def reasons(self):
        """Why each child isn't expected on this drop-off, if they aren't."""
        absences = attendance.absences_on(self.day, list(self.student_ids))
        return {
            sid: absent_reason(attendance.as_reason_input(absence), self.key)
            for sid, absence in absences.items()
        }

    def to_dict(self):
        record = self.record
        started_at = record.started_at if record else None
        ended_at = record.ended_at if record else None
        marks = self.marks(MarkStep.STOP)
        boarding = None
        if self.kind == "evening":
            reasons = self.reasons()
            board_marks = self.marks(MarkStep.BOARDING)
            boarding = boarding_check(self.riders, reasons, board_marks)
            marks = dropoff_marks(self.riders, reasons, board_marks, marks)
        run = trip_run(self.kind, self.stops, self.riders, marks)
        return {
            "id": self.key,
            "kind": self.kind,
            "name": self.trip_time["name"],
            "bus": {**self.bus.to_dict(), "route": self.route.name},
            "status": trip_status(started_at, ended_at),
            "startedAt": iso(started_at),
            "startsAt": at_nairobi(self.day, self.trip_time["time"]).isoformat(),
            "endsAt": ends_at(self.stops),
            "boarding": boarding,
            **run,
        }


def todays_views(driver_id, day):
    trips_by_id = {t["id"]: t for t in active_trips()}
    riders = on_route_riders()
    rows = [r for r in driver_rows(driver_id, day) if r.trip_id in trips_by_id]
    rows.sort(key=lambda r: (trips_by_id[r.trip_id]["time"], r.bus_id))
    return [
        TripView(row, trips_by_id, riders, record_of(day, row.trip_id, row.bus_id)) for row in rows
    ]


def view_of(trip_key_):
    """The signed-in driver's trip with this key, today or not: (row, view).
    Someone else's trip is not found, like one that doesn't exist."""
    driver_id = current_user.id
    row = next(
        (
            r
            for r in db.session.scalars(
                db.select(Shift).where(Shift.driver_id == driver_id, Shift.route_id.is_not(None))
            )
            if trip_key(r.date, r.trip_id, r.bus_id) == trip_key_
        ),
        None,
    )
    trips_by_id = {t["id"]: t for t in active_trips()}
    if row is None or row.trip_id not in trips_by_id:
        raise ApiError(404, "NOT_FOUND", NOT_FOUND)
    record = record_of(row.date, row.trip_id, row.bus_id)
    return row, TripView(row, trips_by_id, on_route_riders(), record)


def driver_json(user):
    """The contract's Driver, for the driver themself (no email)."""
    profile = user.driver_profile
    return {
        "id": str(user.id),
        "name": user.name,
        "phone": user.phone,
        "licence": profile.licence if profile else "",
        "photoUrl": photo_url(profile.photo_key) if profile else None,
    }


def todays_bus(views):
    return views[0].to_dict()["bus"] if views else None


# ── The day and the running trip ──────────────────────────────────────────


@bp.get("/driver/day")
@driver_only
def get_driver_day():
    views = todays_views(current_user.id, today())
    trips = [v.to_dict() for v in views]
    running = running_trip(current_user.id)
    return {
        "driver": driver_json(current_user),
        "bus": trips[0]["bus"] if trips else None,
        "trips": trips,
        "activeTripId": running.key if running else None,
    }


@bp.get("/driver/trips/active")
@driver_only
def get_active_trip():
    """Polled every 10 s while a trip runs; 204 when none is."""
    running = running_trip(current_user.id)
    if running is None:
        return "", 204
    _, view = view_of(running.key)
    trip = view.to_dict()
    last = latest_position(running.id)
    first = trip["stops"][0]["position"] if trip["stops"] else None
    return {
        **trip,
        "officePhone": current_app.config["OFFICE_PHONE"],
        # The phone's last position; the first stop until one arrives.
        "busPosition": last.position if last else first,
        "updatedAt": iso(now()),
    }


# ── Start and end ─────────────────────────────────────────────────────────


@bp.post("/driver/trips/<trip_id>/start")
@driver_only
def start(trip_id):
    row, view = view_of(trip_id)
    if row.date != today():
        refuse("NOT_TODAY", "This trip isn't today.")
    record = view.record
    if record is not None and record.has_ended:
        refuse("TRIP_ENDED", "This trip has already ended.")
    if record is not None and record.is_running:
        return "", 204  # pressed twice
    if view.kind == "evening" and not view.to_dict()["boarding"]["isComplete"]:
        refuse(
            "BOARDING_INCOMPLETE", "Check every student at boarding first: on board or not here."
        )
    try:
        trip = start_trip(row, now(), running=running_trip(current_user.id), trip=record)
    except TripRunning:
        refuse("TRIP_RUNNING", "Finish the trip you are on first.")
    db.session.add(trip)
    db.session.commit()
    # Module 8 tells the parents; until then it is a log line.
    log.info("trip.started", trip=trip.key, riders=len(view.student_ids))
    return "", 204


@bp.post("/driver/trips/<trip_id>/end")
@driver_only
def end(trip_id):
    _, view = view_of(trip_id)
    record = view.record
    if record is None or record.started_at is None:
        refuse("TRIP_NOT_STARTED", "Start the trip before marking students.")
    if record.has_ended:
        refuse("TRIP_ENDED", "This trip has already ended.")
    if not view.to_dict()["isEveryoneMarked"]:
        refuse("NOT_ALL_MARKED", "Mark every student before ending the trip.")
    record.end(now())
    db.session.commit()
    log.info("trip.ended", trip=record.key)
    return "", 204


# ── Marks at the stops ────────────────────────────────────────────────────


def running_view_for_mark(trip_id, rider_id):
    row, view = view_of(trip_id)
    record = view.record
    if record is None or record.started_at is None:
        refuse("TRIP_NOT_STARTED", "Start the trip before marking students.")
    if record.has_ended:
        refuse("TRIP_ENDED", "This trip has already ended.")
    if rider_id not in view.student_ids:
        refuse("NOT_ON_TRIP", "This student isn’t on this trip.")
    return row, view, record


NO_ABSENT = (
    "On a drop-off, mark each child dropped off. Children who didn’t board were marked at school."
)


def locked_on_dropoff(view, rider_id):
    """A child already marked absent on this drop-off (absent for the day or
    missing at boarding): the driver can't change it."""
    marks = view.to_dict()["stops"]
    for stop in marks:
        for rider in stop["riders"]:
            if rider["id"] == rider_id and (rider["mark"] or {}).get("isLocked"):
                return True
    return False


@bp.put("/driver/trips/<trip_id>/marks/<rider_id>")
@driver_only
def put_mark(trip_id, rider_id):
    body = StopMarkSchema().load(request.get_json(silent=True) or {})
    _, view, record = running_view_for_mark(trip_id, rider_id)
    if view.kind == "evening" and (body["mark"] == "absent" or locked_on_dropoff(view, rider_id)):
        refuse("NO_ABSENT_ON_DROPOFF", NO_ABSENT)
    check_mark_for_kind(view.kind, body["mark"])
    at = now()
    mark = Mark(body["mark"])
    record.set_mark(rider_id, MarkStep.STOP, mark, at)
    if view.kind == "morning":
        if mark == Mark.ABSENT:
            attendance.mark_absent(view.day, rider_id, attendance.PICKUP, record, at)
        else:
            attendance.unmark_absent(view.day, rider_id, attendance.PICKUP, record)
    db.session.commit()
    log.info("trip.marked", trip=record.key, student_id=rider_id, mark=mark.value)
    return "", 204


@bp.delete("/driver/trips/<trip_id>/marks/<rider_id>")
@driver_only
def delete_mark(trip_id, rider_id):
    _, view, record = running_view_for_mark(trip_id, rider_id)
    if view.kind == "evening" and locked_on_dropoff(view, rider_id):
        refuse("NO_ABSENT_ON_DROPOFF", NO_ABSENT)
    record.set_mark(rider_id, MarkStep.STOP, None, now())
    if view.kind == "morning":
        # An undone pickup absence is cleared from the day's attendance.
        attendance.unmark_absent(view.day, rider_id, attendance.PICKUP, record)
    db.session.commit()
    return "", 204


# ── The boarding check at school ──────────────────────────────────────────


def boarding_view(trip_id, rider_id):
    row, view = view_of(trip_id)
    if view.kind != "evening":
        refuse("NOT_A_DROPOFF", "Boarding is checked on drop-offs.")
    record = view.record
    if record is not None and record.started_at is not None:
        refuse("TRIP_LEFT", "This trip has already left school.")
    if rider_id not in view.student_ids:
        refuse("NOT_ON_TRIP", "This student isn’t on this trip.")
    if record is None:
        record = trip_for_row(row)
        db.session.add(record)
        db.session.flush()
        view.record = record
    return view, record


@bp.put("/driver/trips/<trip_id>/boarding/<rider_id>")
@driver_only
def put_boarding(trip_id, rider_id):
    body = BoardingMarkSchema().load(request.get_json(silent=True) or {})
    view, record = boarding_view(trip_id, rider_id)
    at = now()
    mark = Mark(body["mark"])
    record.set_mark(rider_id, MarkStep.BOARDING, mark, at)
    if mark == Mark.MISSING:
        attendance.mark_absent(view.day, rider_id, attendance.BOARDING, record, at)
    else:
        attendance.unmark_absent(view.day, rider_id, attendance.BOARDING, record)
    db.session.commit()
    log.info("trip.boarding", trip=record.key, student_id=rider_id, mark=mark.value)
    return "", 204


@bp.delete("/driver/trips/<trip_id>/boarding/<rider_id>")
@driver_only
def delete_boarding(trip_id, rider_id):
    view, record = boarding_view(trip_id, rider_id)
    record.set_mark(rider_id, MarkStep.BOARDING, None, now())
    attendance.unmark_absent(view.day, rider_id, attendance.BOARDING, record)
    db.session.commit()
    return "", 204


# ── Positions (Part 2) ────────────────────────────────────────────────────


@bp.post("/driver/positions")
@driver_only
def send_position():
    """Stored against the running trip, or answered 204 and dropped: no
    trip running, too soon after the last one kept, or out of the clock
    window (live.keep_position). The phone never has to stop for it."""
    body = PositionSchema().load(request.get_json(silent=True) or {})
    running = running_trip(current_user.id)
    if running is None:
        return "", 204
    last = latest_position(running.id)
    if keep_position(body["recordedAt"], last.recorded_at if last else None, now()):
        latitude, longitude = body["position"]
        db.session.add(
            TripPosition(
                trip_id=running.id,
                latitude=latitude,
                longitude=longitude,
                accuracy=body["accuracy"],
                recorded_at=body["recordedAt"],
            )
        )
        db.session.commit()
    return "", 204


# ── The driver's profile ──────────────────────────────────────────────────


@bp.get("/driver/profile")
@driver_only
def get_profile():
    return {
        "driver": driver_json(current_user),
        "bus": todays_bus(todays_views(current_user.id, today())),
    }


@bp.patch("/driver/profile")
@driver_only
def update_phone():
    body = DriverPhoneSchema().load(request.get_json(silent=True) or {})
    before = current_user.phone
    current_user.phone = body["phone"]
    db.session.commit()
    # Module 8 tells the office; until then it is a log line.
    log.info("driver.phone_changed", driver_id=str(current_user.id), before=before)
    return driver_json(current_user)
