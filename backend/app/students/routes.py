"""The Parent endpoints for children (Module 2, Part 1). The office's
applications and students follow in Parts 2 and 3."""

import secrets

from flask import jsonify, request
from flask_jwt_extended import current_user

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.fleet.trip_times import NAIROBI, sort_trips, trip_for
from app.logs import log
from app.models import Bus, Place, PlaceKind, Role, Route, Stage, Student, TripTime
from app.photos import photo_url, store_photo
from app.security import role_required
from app.students import bp
from app.students.buses import KIND_OF_RUN, bus_of, route_buses
from app.students.placing import place_run, remove_if_unused
from app.students.rules import (
    is_accepted,
    limit_message,
    locked_change,
    places_changed,
    same_pin,
)
from app.students.schemas import ChildSchema, NewChildSchema
from app.terms import current_term, not_billed

parent_only = role_required(Role.PARENT)


# ── A child as the parent sees them ───────────────────────────────────────


def active_trips():
    trips = db.session.scalars(db.select(TripTime).where(TripTime.removed_at.is_(None)))
    return sort_trips([t.to_dict() for t in trips])


def child_json(student, trips):
    """The contract's Child."""

    # The bus each run boards comes from the Schedule (decided 7 Dec 2026).
    buses = route_buses(now().astimezone(NAIROBI).date())
    bus_ids = {run: bus_of(student, run, trips, buses) for run in ("morning", "evening")}

    def trip_name(run):
        # The pickup or drop-off time for the child's grade, once they are
        # on a route for that run.
        if not getattr(student, f"{run}_route_id"):
            return None
        trip = trip_for(trips, run, student.grade)
        return {"name": trip["name"], "time": trip["time"]} if trip else None

    def bus(bus_id):
        found = db.session.get(Bus, bus_id) if bus_id else None
        return found.to_dict() if found else None

    pickup = student.place(PlaceKind.PICKUP)
    dropoff = student.place(PlaceKind.DROPOFF)
    child = {
        "id": student.id,
        "name": student.name,
        "photoUrl": photo_url(student.photo_key),
        "grade": student.grade,
        "plan": student.plan.value,
        "stage": student.stage.value,
        "pickup": pickup.to_dict() if pickup else None,
        "dropoff": dropoff.to_dict() if dropoff else None,
        "morningRouteId": student.morning_route_id,
        "morningBusId": bus_ids["morning"],
        "eveningRouteId": student.evening_route_id,
        "eveningBusId": bus_ids["evening"],
        "pickupTrip": trip_name("morning"),
        "dropoffTrip": trip_name("evening"),
        "morningBus": bus(bus_ids["morning"]),
        "eveningBus": bus(bus_ids["evening"]),
        # The driver shows only while the child's bus is on its way (FR-2.6);
        # live trips come with Module 6.
        "activeRun": None,
        # Real fees come with Module 7 (decided 3 Dec 2026).
        "fees": not_billed(),
    }
    if student.stage == Stage.DECLINED:
        child["declineReason"] = student.decline_reason
    return child


def own_child_or_404(child_id):
    """One of the signed-in parent's children. Another family's child gets
    the same 404 as a missing one, so ids can't be probed."""
    student = db.session.get(Student, child_id)
    if student is None or student.parent_id != current_user.id:
        raise ApiError(404, "NOT_FOUND", "We could not find that child.")
    return student


def child_form(schema):
    """The multipart form: text fields, the photo, and the places as JSON parts."""
    return schema().load({**request.form.to_dict(), "photo": request.files.get("photo")})


def set_places(student, places):
    """Saves the places the plan needs. A place whose pin didn't move keeps
    its stop; a moved pin, or a new place, has none for now. Returns the
    ids of the stops left behind, to remove if nobody uses them."""
    kept, left = [], []
    for kind, values in places.items():
        place = student.place(kind)
        if place is None:
            place = Place(kind=kind)
        elif not same_pin([place.latitude, place.longitude], values["position"]):
            left.append(place.stop_id)
            place.stop_id = None
        place.address = values["address"]
        place.landmark = values["landmark"]
        place.latitude, place.longitude = values["position"]
        kept.append(place)
    left += [p.stop_id for p in student.places if p not in kept]
    student.places = kept  # delete-orphan removes a place the plan dropped
    return [stop_id for stop_id in left if stop_id]


def restop(student, left):
    """After the parent's change (Part 4): stops nobody uses go, and a run
    that still has a route but whose pin moved gets a stop on that route
    again, shared or new. The bus stays the route's, so no seat check."""
    db.session.flush()
    for stop_id in left:
        remove_if_unused(stop_id)
    for run in student.plan.runs:
        route_id = getattr(student, f"{run}_route_id")
        place = student.place(KIND_OF_RUN[run])
        if route_id and place is not None and not place.stop_id:
            place_run(student, run, db.session.get(Route, route_id))


# ── The endpoints ─────────────────────────────────────────────────────────


@bp.get("/parent/family")
@parent_only
def get_family():
    """Everything the parent Home page needs in one request."""
    today = now().astimezone(NAIROBI).date()
    trips = active_trips()
    students = db.session.scalars(
        db.select(Student)
        .where(Student.parent_id == current_user.id)
        .order_by(Student.applied_at, Student.id)
    ).all()
    children = [child_json(s, trips) for s in students]
    fee = sum(c["fees"]["fee"] for c in children)
    paid = sum(c["fees"]["paid"] for c in children)
    return {
        "parent": {
            "name": current_user.name,
            "email": current_user.email,
            "phone": current_user.phone,
        },
        "term": current_term(today),
        "today": today.isoformat(),
        "children": children,
        "totals": {"fee": fee, "paid": paid, "balance": fee - paid},
        # Notifications come with Module 8.
        "unreadCount": 0,
    }


@bp.post("/parent/children")
@parent_only
def add_child():
    """A new child is an application: the office accepts it, then puts the
    child on a route and a bus (FR-2.5)."""
    values = child_form(NewChildSchema)
    student = Student(
        id=f"child-{secrets.token_hex(4)}",
        parent_id=current_user.id,
        name=values["full_name"],
        grade=values["grade"],
        plan=values["plan"],
        stage=Stage.APPLIED,
        photo_key=store_photo(values["photo"], "children"),
    )
    set_places(student, values["places"])
    db.session.add(student)
    db.session.commit()
    # Module 8 tells the office; until then it is a log line.
    log.info("child.applied", child_id=student.id)
    return jsonify(child_json(student, active_trips())), 201


@bp.get("/parent/children/<child_id>")
@parent_only
def get_child(child_id):
    return child_json(own_child_or_404(child_id), active_trips())


@bp.put("/parent/children/<child_id>")
@parent_only
def change_child(child_id):
    """Changes a child, within the limits decided on 3 Dec 2026 (see
    app/students/rules.py). Every limit is checked before anything changes.
    While the child is still an application, or was declined, the parent
    can correct anything: limits start once the office has accepted them.
    Saving a declined child sends it back to the office as a new
    application (decided 3 Dec 2026)."""
    student = own_child_or_404(child_id)
    values = child_form(ChildSchema)
    moment = now()
    accepted = is_accepted(student.stage)

    message = locked_change(
        student.stage,
        {"name": student.name, "grade": student.grade},
        {"name": values["full_name"], "grade": values["grade"]},
    )
    if message:
        raise ApiError(409, "DETAILS_LOCKED", message)

    plan_changed = values["plan"] != student.plan
    saved_places = {p.kind: {**p.to_dict(), "position": [p.latitude, p.longitude]}
                    for p in student.places}  # fmt: skip
    moved = places_changed(saved_places, values["places"])
    if accepted:
        checks = [
            ("plan", plan_changed, student.plan_changed_at, 1, "CHANGE_LIMIT"),
            ("places", moved, student.places_changed_at, 1, "CHANGE_LIMIT"),
            ("photo", values["photo"] is not None, student.photo_changed_at, 12, "PHOTO_LIMIT"),
        ]
        for what, changing, last, months, code in checks:
            message = changing and limit_message(what, student.name, last, months, moment)
            if message:
                raise ApiError(409, code, message)

    student.name = values["full_name"]
    student.grade = values["grade"]
    if plan_changed:
        student.plan = values["plan"]
        # A run the plan no longer has loses its route.
        for run in ("morning", "evening"):
            if run not in student.plan.runs:
                setattr(student, f"{run}_route_id", None)
        if accepted:
            student.plan_changed_at = moment
    if moved or plan_changed:
        # A plan change adds or drops a place; that alone isn't a places change.
        restop(student, set_places(student, values["places"]))
    if moved and accepted:
        student.places_changed_at = moment
    if values["photo"] is not None:
        student.photo_key = store_photo(values["photo"], "children")
        if accepted:
            student.photo_changed_at = moment
    resubmitted = student.stage == Stage.DECLINED
    if resubmitted:
        student.resubmit(moment)
    db.session.commit()
    log.info("child.updated", child_id=student.id, plan=plan_changed, places=moved)
    if resubmitted:
        # Module 8 tells the office; until then it is a log line.
        log.info("child.applied", child_id=student.id, again=True)
    return child_json(student, active_trips())


# ── What the parent screens need from later modules ───────────────────────
# The Home page loads these with the family. Until their modules exist they
# answer the way the contract allows for "nothing yet", so the screens work.


@bp.get("/parent/term")
@parent_only
def get_term():
    """The current term and its fee, for each plan's price in the child form."""
    return current_term(now().astimezone(NAIROBI).date())


@bp.get("/parent/notifications")
@parent_only
def get_notifications():
    """Notifications come with Module 8; until then there are none."""
    return jsonify([])


@bp.post("/parent/notifications/read")
@parent_only
def mark_notifications_read():
    return "", 204


@bp.get("/parent/trip")
@parent_only
def get_trip():
    """Live trips come with Module 6; until then, "no pickup today"."""
    return "", 204


@bp.get("/parent/trip/status")
@parent_only
def get_trip_status():
    return "", 204
