"""The office's New applications screen (Module 2, Part 2): the list, and
Accept, Decline and Reopen (api/openapi.yaml, Admin · Today)."""

from flask import request

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.logs import log
from app.models import AlreadyHandled, PlaceKind, Role, Stage, Student
from app.photos import photo_url
from app.security import role_required
from app.students import bp
from app.students.routes import active_trips
from app.students.rules import nairobi_day, newest_decision_first, oldest_first, plan_trips
from app.students.schemas import DeclineSchema

admin_only = role_required(Role.ADMIN)

NOT_FOUND = "We could not find that student."
ALREADY_HANDLED = "This application has already been handled. Reload to see the latest."


def application_json(student, trips):
    """The contract's Application."""
    pickup = student.place(PlaceKind.PICKUP)
    dropoff = student.place(PlaceKind.DROPOFF)
    return {
        "id": student.id,
        "name": student.name,
        "grade": student.grade,
        "photoUrl": photo_url(student.photo_key),
        "plan": student.plan.value,
        # One parent account per child in version 1 (FR-2.1).
        "guardian": {"name": student.parent.name, "phone": student.parent.phone},
        "pickup": pickup.to_dict() if pickup else None,
        "dropoff": dropoff.to_dict() if dropoff else None,
        "submittedOn": nairobi_day(student.applied_at),
        "decidedOn": nairobi_day(student.decided_at),
        "declineReason": student.decline_reason,
        "trips": plan_trips(student.plan, student.grade, trips),
    }


def students_at(stage):
    return db.session.scalars(db.select(Student).where(Student.stage == stage)).all()


@bp.get("/admin/applications")
@admin_only
def list_applications():
    trips = active_trips()
    waiting = students_at(Stage.NEEDS_ROUTE)
    # Accepted and never placed: they stay on their card until the office
    # chooses their routes (Part 4). The rest were taken off a route later.
    accepted = sorted(
        (s for s in waiting if s.awaits_first_route), key=lambda s: (s.decided_at, s.id)
    )
    return {
        "pending": [application_json(s, trips) for s in oldest_first(students_at(Stage.APPLIED))],
        "accepted": [application_json(s, trips) for s in accepted],
        "declined": [
            application_json(s, trips) for s in newest_decision_first(students_at(Stage.DECLINED))
        ],
        "needsRouteCount": sum(1 for s in waiting if not s.awaits_first_route),
        "today": nairobi_day(now()),
    }


def decide(student_id, change, event, **details):
    """Locks the child's row, makes the change, and answers with the
    application. Two staff deciding at once: the second waits for the
    lock, then finds the stage already changed and gets 409."""
    student = db.session.scalar(
        db.select(Student).where(Student.id == student_id).with_for_update()
    )
    if student is None:
        raise ApiError(404, "NOT_FOUND", NOT_FOUND)
    try:
        change(student)
    except AlreadyHandled:
        db.session.rollback()
        raise ApiError(409, "ALREADY_HANDLED", ALREADY_HANDLED) from None
    db.session.commit()
    # Module 8 tells the parent; until then it is a log line.
    log.info(event, child_id=student.id, **details)
    return application_json(student, active_trips())


@bp.post("/admin/applications/<student_id>/accept")
@admin_only
def accept_application(student_id):
    """The child becomes a student who needs a route. Fees start once they
    have a bus (Module 7)."""
    return decide(student_id, lambda s: s.accept(now()), "application.accepted")


@bp.post("/admin/applications/<student_id>/decline")
@admin_only
def decline_application(student_id):
    """Declines with a reason the parent sees on their Home page."""
    reason = DeclineSchema().load(request.get_json(silent=True) or {})["reason"]
    return decide(student_id, lambda s: s.decline(reason, now()), "application.declined")


@bp.post("/admin/applications/<student_id>/reopen")
@admin_only
def reopen_application(student_id):
    """Puts a declined application back in the list, to decide again."""
    return decide(student_id, lambda s: s.reopen(), "application.reopened")
