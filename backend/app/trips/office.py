"""The office's side of the day's attendance (Module 6, Part 1): Mark
present, and a student's day for their page."""

from flask_jwt_extended import current_user

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet.trip_times import trip_for
from app.models import Role, Student
from app.security import role_required
from app.students.routes import active_trips
from app.students.rules import first_name
from app.trips import attendance
from app.trips.driver import bp, today

admin_only = role_required(Role.ADMIN)


def student_today(student, day, trips=None):
    """The contract's StudentToday. Where the child is on a running trip
    (`ride`) comes with the live views in Part 2."""
    trips = trips if trips is not None else active_trips()
    return {
        "date": day.isoformat(),
        "absence": attendance.absence_json(attendance.absence_on(day, student.id)),
        "ride": None,
        "trips": {
            run: trip_for(trips, run, student.grade) if run in student.plan.runs else None
            for run in ("morning", "evening")
        },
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
