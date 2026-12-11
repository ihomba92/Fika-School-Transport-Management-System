"""The office's side of the day's attendance (Module 6, Part 1): Mark
present, and a student's day for their page."""

from flask_jwt_extended import current_user

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet.routes import driver_json as fleet_driver_json
from app.fleet.shifts import plural
from app.fleet.trip_times import NAIROBI, current_trip, trip_for
from app.models import (
    Absence,
    AbsentAt,
    Bus,
    MarkStep,
    PlaceKind,
    Role,
    Shift,
    Stage,
    Student,
    User,
    latest_position,
)
from app.payments.billing import fee_book
from app.security import role_required
from app.students.buses import on_route_riders
from app.students.routes import active_trips
from app.students.rules import first_name
from app.terms import current_term
from app.trips import attendance
from app.trips.driver import TripView, bp, record_of, today
from app.trips.live import bus_status, delay_minutes, delayed, last_passed_index, upcoming
from app.trips.parents import ride_kind
from app.trips.rules import iso

admin_only = role_required(Role.ADMIN)


def student_today(student, day, trips=None):
    """The contract's StudentToday: today's absence, and where the child is
    on the trip on now (`ride`, Part 3)."""
    trips = trips if trips is not None else active_trips()
    absence = attendance.absence_on(day, student.id)
    return {
        "date": day.isoformat(),
        "absence": attendance.absence_json(absence),
        "ride": None if absence is not None and absence.is_absent else ride_of(student, trips),
        "trips": {
            run: trip_for(trips, run, student.grade) if run in student.plan.runs else None
            for run in ("morning", "evening")
        },
    }


def child_trip_row(student, run, trip, day):
    """The shift row that carries a child on a run today: their route, the
    stretch of their stop, and the trip time of their grade. None without."""
    from app.students.buses import stretch_of

    route_id = getattr(student, f"{run}_route_id")
    if trip is None or route_id is None or run not in student.plan.runs:
        return None
    return db.session.scalar(
        db.select(Shift).where(
            Shift.date == day,
            Shift.trip_id == trip["id"],
            Shift.route_id == route_id,
            Shift.stretch == stretch_of(student, run),
        )
    )


def ride_of(student, trips):
    """Where the child is, if their trip is the one on now."""
    at = now()
    day = at.astimezone(NAIROBI).date()
    on_now = current_trip(trips, at)
    if on_now is None:
        return None
    run = on_now["run"]
    if trip_for(trips, run, student.grade) != on_now:
        return None
    row = child_trip_row(student, run, on_now, day)
    if row is None:
        return None
    view = TripView(row, {t["id"]: t for t in trips}, on_route_riders(),
                    record_of(day, row.trip_id, row.bus_id))  # fmt: skip
    live, stops = live_bus(view, at, with_stops=True)
    place = student.place(PlaceKind.PICKUP if run == "morning" else PlaceKind.DROPOFF)
    stop = next((s for s in stops if place and s["id"] == place.stop_id), None)
    mark = view.record.mark_of(student.id, MarkStep.STOP) if view.record else None
    return {
        "kind": ride_kind(run, live["status"], mark.mark.value if mark else None),
        "trip": live["trip"],
        "bus": {"id": view.bus.id, "number": view.bus.number},
        "stop": {"id": stop["id"], "name": stop["name"]} if stop else None,
        "dueAt": stop["arrivesAt"] if stop else None,
    }


@bp.post("/admin/students/<student_id>/present")
@admin_only
def mark_present(student_id):
    """Clears today's absence, so the child is expected again: on a drop-off
    the driver sees them again, unlocked."""
    student = db.session.get(Student, student_id)
    if student is None:
        raise ApiError(404, "NOT_FOUND", "We could not find that student.")
    day = today()
    absence = attendance.absence_on(day, student_id)
    if absence is None or not absence.is_absent:
        raise ApiError(409, "NOT_ABSENT", f"{first_name(student.name)} isn't marked absent today.")
    absence.clear(now(), current_user.id)
    db.session.commit()
    return student_today(student, day)


# ── The live map and the dashboard (Part 2) ──────────────────────────────

RUNNING = ("on-time", "late", "signal-lost")


def live_bus(view, now_, with_stops=False):
    """One bus on the shift on now, as the contract's LiveBus. With
    `with_stops`, also its stops in full (position, time), as late as the
    bus: (live bus, stops)."""
    record = view.record
    started = record.started_at if record else None
    ended = record.ended_at if record else None
    trip = view.to_dict()
    delay = delay_minutes(view.planned, trip, started, now_)
    stops = delayed(view.planned, delay)
    last = latest_position(record.id) if record and started else None
    status = bus_status(started, ended, last.recorded_at if last else None, delay, now_)
    driver_id = record.driver_id if record and started else view.row.driver_id
    driver = db.session.get(User, driver_id) if driver_id else None
    stop_count = max(len(stops) - 1, 0)
    if status == "not-started":
        passed = 0
    elif status == "arrived":
        passed = stop_count
    else:
        passed = last_passed_index(trip)
    next_stop = None if status == "arrived" or not stops else stops[trip["nextStopIndex"]]
    found = {
        "shiftId": view.key,
        "trip": {k: view.trip_time[k] for k in ("id", "name", "run", "time")},
        "stops": [{k: s[k] for k in ("id", "name", "arrivesAt")} for s in stops],
        "bus": {
            **view.bus.to_dict(),
            "route": view.route.name,
            "driver": fleet_driver_json(driver) if driver else None,
        },
        # The road, once the router has drawn it (Modules 4 and 5).
        "route": view.route_dict.get("line") or [s["position"] for s in stops],
        "school": stops[-1] if view.kind == "morning" else stops[0],
        "riderCount": trip["riderCount"],
        "onBoard": 0 if status == "arrived" else trip["onBoard"],
        "upcoming": [] if status == "arrived" else upcoming(stops, trip),
        "isRunning": status in RUNNING,
        "position": last.position if last else stops[0]["position"],
        "nextStop": next_stop,
        "stopsPassed": passed,
        "stopCount": stop_count,
        "delayMinutes": delay,
        "status": status,
    }
    if ended is not None:
        found["arrivedAt"] = iso(ended)
    if last is not None:
        found["lastSeenAt"] = iso(last.recorded_at)
    return (found, stops) if with_stops else found


def shift_on_now(now_):
    """The trip time on now (or next today) and its buses with a route."""
    trips = active_trips()
    trip = current_trip(trips, now_)
    if trip is None:
        return None, []
    day = now_.astimezone(NAIROBI).date()
    rows = db.session.scalars(
        db.select(Shift).where(
            Shift.date == day, Shift.trip_id == trip["id"], Shift.route_id.is_not(None)
        )
    ).all()
    trips_by_id = {t["id"]: t for t in trips}
    riders = on_route_riders()
    views = [
        TripView(row, trips_by_id, riders, record_of(day, row.trip_id, row.bus_id)) for row in rows
    ]
    buses = [live_bus(view, now_) for view in views]
    buses.sort(key=lambda b: b["bus"]["number"])
    return trip, buses


@bp.get("/admin/live")
@admin_only
def get_live_buses():
    """Every bus on the shift on now; the live map polls it every 10 s."""
    at = now()
    trip, buses = shift_on_now(at)
    return {"buses": buses, "trip": trip, "updatedAt": iso(at)}


def missing_at_boarding(day):
    """Today's children marked missing at the boarding check, not cleared."""
    return db.session.scalars(
        db.select(Absence)
        .where(Absence.date == day, Absence.at == AbsentAt.BOARDING, Absence.cleared_at.is_(None))
        .order_by(Absence.marked_at)
    ).all()


def attention_items(day, buses, fees=None):
    """What the office should look at now, most urgent first."""
    items = []
    for absence in missing_at_boarding(day):
        student = db.session.get(Student, absence.student_id)
        bus = db.session.get(Bus, absence.trip.bus_id) if absence.trip else None
        items.append(
            {
                "kind": "boarding",
                "title": f"{student.name} didn't board {bus.number if bus else 'the bus'} "
                "at school",
                "detail": f"The driver marked {student.name} ({student.grade}) missing at "
                f"{iso(absence.marked_at)[11:16]}. They aren't on the bus home.",
                "action": {
                    "label": f"Call {student.parent.name}",
                    "href": f"tel:{student.parent.phone}",
                },
                "link": {"label": "Open profile", "to": f"/admin/students/{student.id}"},
            }
        )
    for bus in (b for b in buses if b["status"] == "signal-lost"):
        driver = bus["bus"]["driver"]
        since = bus.get("lastSeenAt")
        items.append(
            {
                "kind": "signal",
                "title": f"{bus['bus']['number']} has no signal",
                "detail": (
                    f"No location since {since[11:16]}" if since else "No location since it left"
                )
                + f" with {bus['onBoard']} students on board.",
                "action": {"label": f"Call {driver['name']}", "href": f"tel:{driver['phone']}"}
                if driver
                else None,
            }
        )
    if fees and fees["flagged"]:
        items.append(
            {
                "kind": "fees",
                "title": f"{plural(fees['flagged'], 'account')} past the grace period",
                "detail": f"KES {fees['flaggedBalance']:,} is overdue. Removing a student "
                "from a bus needs your confirmation.",
                "action": {"label": "Review accounts", "to": "/admin/students?fees=overdue"},
            }
        )
    applications = count_at(Stage.APPLIED)
    if applications:
        items.append(
            {
                "kind": "applications",
                "title": f"{plural(applications, 'new application')} to review",
                "detail": "Parents added these children. Accept them into Fika, "
                "or decline with a reason.",
                "action": {"label": "Review applications", "to": "/admin/applications"},
            }
        )
    waiting = count_waiting_again()
    if waiting:
        items.append(
            {
                "kind": "waiting",
                "title": f"{plural(waiting, 'student')} waiting for a route",
                "detail": "They were taken off their route. Put them back on one from "
                "the Routes page.",
                "action": {"label": "Place them", "to": "/admin/routes"},
            }
        )
    return items


def count_at(stage):
    return db.session.scalar(
        db.select(db.func.count()).select_from(Student).where(Student.stage == stage)
    )


def count_waiting_again():
    return db.session.scalar(
        db.select(db.func.count())
        .select_from(Student)
        .where(Student.stage == Stage.NEEDS_ROUTE, Student.joined_at.is_not(None))
    )


@bp.get("/admin/overview")
@admin_only
def get_admin_overview():
    """Everything the dashboard needs."""
    at = now()
    day = at.astimezone(NAIROBI).date()
    trip, buses = shift_on_now(at)
    evening = trip is not None and trip["run"] == "evening"
    done = (
        sum(b["riderCount"] - b["onBoard"] for b in buses if b["status"] != "not-started")
        if evening
        else sum(b["riderCount"] if b["status"] == "arrived" else b["onBoard"] for b in buses)
    )
    fees = fee_book(day).totals()
    return {
        "now": iso(at),
        "term": current_term(day),
        "trip": trip,
        "buses": buses,
        "stats": {
            "busCount": db.session.scalar(db.select(db.func.count()).select_from(Bus)),
            "busesRunning": sum(1 for b in buses if b["isRunning"]),
            "busesArrived": sum(1 for b in buses if b["status"] == "arrived"),
            "riding": sum(b["riderCount"] for b in buses),
            "done": done,
            "feesCollected": fees["collected"],
            "feesExpected": fees["expected"],
            "flagged": fees["flagged"],
            "applications": count_at(Stage.APPLIED),
            "needsRoute": count_at(Stage.NEEDS_ROUTE),
        },
        "attention": attention_items(day, buses, fees),
    }
