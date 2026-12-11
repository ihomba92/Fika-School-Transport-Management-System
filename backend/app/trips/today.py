"""Where each student is in today's trips, for the Students page (Module 6,
Part 1, asked for on 10 Dec 2026): picked up in the morning, checked at
boarding at school, dropped off. Read from the driver's marks and the day's
absences."""

from app.extensions import db
from app.models import MarkStep, TripMark, TripTime
from app.models.trips import Trip
from app.trips.rules import iso

WAITING = "waiting"


def run_today(on_route, stop_mark, boarding_mark, absence, run):
    """One run's status today (the contract's StudentRunToday), or None when
    the child has no route for that run.

    stop_mark, boarding_mark  {"mark", "at"} or None
    absence                   {"at": "pickup" | "boarding", "cleared": bool} or None
    """
    if not on_route:
        return None
    if stop_mark is not None:
        return stop_mark
    if run == "evening":
        if boarding_mark is not None:
            return boarding_mark
        # Absent this morning and not marked present: not expected home on
        # the bus; the driver sees them locked as absent.
        if absence is not None and not absence["cleared"]:
            return {"mark": "absent", "at": absence["markedAt"]}
    return {"mark": WAITING, "at": None}


def marks_on(day, student_ids):
    """{student id: {(run, step): {"mark", "at"}}} from today's trips."""
    if not student_ids:
        return {}
    rows = db.session.execute(
        db.select(
            TripMark.student_id, TripMark.step, TripMark.mark, TripMark.marked_at, TripTime.run
        )
        .join(Trip, Trip.id == TripMark.trip_id)
        .join(TripTime, TripTime.id == Trip.trip_time_id)
        .where(Trip.date == day, TripMark.student_id.in_(student_ids))
        .order_by(TripMark.marked_at)
    ).all()
    found = {}
    for student_id, step, mark, at, run in rows:
        run = getattr(run, "value", run)
        found.setdefault(student_id, {})[(run, step)] = {"mark": mark.value, "at": iso(at)}
    return found


def today_json(student, marks, absence):
    """The contract's Student.today: {"morning", "evening"}."""

    def absence_input():
        if absence is None:
            return None
        return {
            "at": absence.at.value,
            "cleared": not absence.is_absent,
            "markedAt": iso(absence.marked_at),
        }

    runs = student.plan.runs
    return {
        run: run_today(
            run in runs and getattr(student, f"{run}_route_id") is not None,
            marks.get((run, MarkStep.STOP)),
            marks.get((run, MarkStep.BOARDING)),
            absence_input(),
            run,
        )
        for run in ("morning", "evening")
    }
