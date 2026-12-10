"""Students and places: the tables and the 188 sample students."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students
from app.extensions import db
from app.models import (
    AlreadyHandled,
    DismissedGroup,
    NotAccepted,
    NotOnRoute,
    Place,
    PlaceKind,
    Plan,
    Role,
    Route,
    Stage,
    Student,
    User,
)


@pytest.fixture
def sample_students(app, accounts, trip_times):
    seed_sample_fleet()
    seed_sample_routes()
    return seed_sample_students()


def count(model, *where):
    return db.session.scalar(db.select(db.func.count()).select_from(model).where(*where))


def test_adds_the_188_sample_students_once(app, sample_students):
    assert sample_students == 188
    assert seed_sample_students() == 0
    assert count(Student, Student.stage == Stage.ON_ROUTE) == 179
    assert count(Student, Student.stage == Stage.NEEDS_ROUTE) == 6
    assert count(Student, Student.stage == Stage.APPLIED) == 3


def test_each_guardian_gets_one_parent_account(app, sample_students):
    # 187 guardians: Jane Mwangi, the sample parent, has two children.
    parents = db.session.scalars(
        db.select(User).join(Student, Student.parent_id == User.id).distinct()
    ).all()
    assert len(parents) == 187
    assert {p.role for p in parents} == {Role.PARENT}
    jane = db.session.scalar(db.select(User).where(User.email == "parent@example.com"))
    children = db.session.scalars(db.select(Student).where(Student.parent_id == jane.id)).all()
    assert sorted(c.name for c in children) == ["Baraka Mwangi", "Wanjiku Mwangi"]


def test_a_child_has_the_places_their_plan_needs(app, sample_students):
    wanjiku = db.session.get(Student, "wanjiku")
    assert wanjiku.plan == Plan.BOTH
    assert wanjiku.place(PlaceKind.PICKUP).to_dict() == {
        "address": "Argwings Kodhek Rd, Kilimani, Nairobi",
        "landmark": "Green gate next to Yaya Centre parking exit",
        "position": [-1.2902, 36.78],
        "stopId": "s8",
    }
    assert wanjiku.place(PlaceKind.DROPOFF).stop_id == "s8"

    baraka = db.session.get(Student, "baraka")  # morning only
    assert [p.kind for p in baraka.places] == [PlaceKind.PICKUP]
    evening_only = db.session.get(Student, "bus-01-st11")
    assert [p.kind for p in evening_only.places] == [PlaceKind.DROPOFF]


def test_waiting_students_have_no_stop_yet(app, sample_students):
    waiting = db.session.get(Student, "waiting-1")
    assert waiting.stage == Stage.NEEDS_ROUTE
    assert waiting.decided_at is not None
    assert {p.stop_id for p in waiting.places} == {None}
    assert db.session.get(Student, "waiting-7").decided_at is None  # still an application


def test_a_declined_child_needs_a_reason(app, sample_students):
    child = db.session.get(Student, "waiting-7")
    child.stage = Stage.DECLINED
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_a_place_needs_a_real_address(app, sample_students):
    db.session.add(
        Place(student_id="waiting-7", kind=PlaceKind.DROPOFF, address="X", latitude=0, longitude=0)
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


# ── The office's decision (Part 2) ────────────────────────────────────────

NOON = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def application(app, sample_students):
    return db.session.get(Student, "waiting-9")  # Dalia Wekesa, applied


def test_accepting_makes_a_student_who_needs_a_route(app, application):
    application.accept(NOON)
    db.session.commit()
    assert application.stage == Stage.NEEDS_ROUTE
    assert application.decided_at == NOON


def test_declining_keeps_the_reason_for_the_parent(app, application):
    application.decline("Our buses near you are full this term.", NOON)
    db.session.commit()
    assert application.stage == Stage.DECLINED
    assert application.decline_reason == "Our buses near you are full this term."


def test_reopening_forgets_the_decision_but_not_the_application_date(app, application):
    applied = application.applied_at
    application.decline("Too far.", NOON)
    application.reopen()
    db.session.commit()
    assert application.stage == Stage.APPLIED
    assert (application.decline_reason, application.decided_at) == (None, None)
    assert application.applied_at == applied


def test_a_parent_saving_a_declined_child_applies_again_that_day(app, application):
    application.decline("Too far.", NOON)
    later = NOON + timedelta(days=4)
    application.resubmit(later)
    db.session.commit()
    assert application.stage == Stage.APPLIED
    assert application.applied_at == later


@pytest.mark.parametrize(
    ("change", "stage"),
    [
        (lambda s: s.accept(NOON), Stage.NEEDS_ROUTE),
        (lambda s: s.decline("Too far.", NOON), Stage.ON_ROUTE),
        (lambda s: s.reopen(), Stage.APPLIED),
        (lambda s: s.resubmit(NOON), Stage.NEEDS_ROUTE),
    ],
)
def test_a_change_from_the_wrong_stage_is_already_handled(app, application, change, stage):
    application.stage = stage
    with pytest.raises(AlreadyHandled):
        change(application)


@pytest.mark.parametrize(
    ("stage", "reason", "decided"),
    [
        (Stage.APPLIED, None, NOON),  # waiting, yet decided
        (Stage.NEEDS_ROUTE, None, None),  # accepted, with no date
        (Stage.ON_ROUTE, "Too far.", NOON),  # a reason left behind
    ],
)
def test_the_database_refuses_a_half_made_decision(app, application, stage, reason, decided):
    application.stage = stage
    application.decline_reason = reason
    application.decided_at = decided
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


# ── Part 3: what the Students page needs ──────────────────────────────────


def test_students_are_found_by_route_without_reading_every_row(app):
    indexes = {i.name for i in Student.__table__.indexes}
    assert {"ix_students_morning_route_id", "ix_students_evening_route_id"} <= indexes


def test_a_student_has_a_route_but_never_a_bus_of_their_own(app):
    # The bus comes from the Schedule (decided 7 Dec 2026).
    assert not hasattr(Student, "morning_bus_id")
    assert not hasattr(Student, "evening_bus_id")


def test_the_office_phone_is_a_kenyan_number(monkeypatch):
    from app.config import _phone

    monkeypatch.setenv("OFFICE_PHONE", "0722 118 340")
    assert _phone("OFFICE_PHONE", "+254709112200") == "+254722118340"
    monkeypatch.delenv("OFFICE_PHONE")
    assert _phone("OFFICE_PHONE", "+254709112200") == "+254709112200"
    monkeypatch.setenv("OFFICE_PHONE", "12345")
    with pytest.raises(RuntimeError, match="OFFICE_PHONE must be a Kenyan phone"):
        _phone("OFFICE_PHONE", "+254709112200")


# ── Part 4: placed on a route ─────────────────────────────────────────────


def test_an_accepted_child_waits_for_a_first_route(app, application):
    application.accept(NOON)
    assert application.awaits_first_route
    application.place_on_route(NOON)
    db.session.commit()
    assert application.stage == Stage.ON_ROUTE
    assert application.joined_at == NOON
    assert not application.awaits_first_route


def test_moving_to_another_route_keeps_the_day_they_joined(app, application):
    application.accept(NOON)
    application.place_on_route(NOON)
    application.place_on_route(NOON + timedelta(days=30))
    assert application.joined_at == NOON


def test_an_application_cant_be_put_on_a_route(app, application):
    with pytest.raises(NotAccepted):
        application.place_on_route(NOON)


def test_the_sample_school_starts_with_six_children_waiting_on_their_cards(app, sample_students):
    waiting = [s for s in db.session.scalars(db.select(Student)) if s.awaits_first_route]
    assert len(waiting) == 6
    on_route = db.session.scalars(db.select(Student).where(Student.stage == Stage.ON_ROUTE))
    assert all(s.joined_at for s in on_route)


def test_the_database_refuses_on_route_without_a_joined_date(app, application):
    application.accept(NOON)
    application.stage = Stage.ON_ROUTE
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


# ── Modules 4 and 5, Part 3: taken off a route ────────────────────────────


def on_a_route(application):
    application.accept(NOON)
    application.morning_route_id = db.session.scalar(db.select(Route.id).limit(1))
    application.place_on_route(NOON)
    db.session.commit()
    return application


def test_taken_off_a_route_waits_again_and_stays_a_student(app, application):
    student = on_a_route(application)
    student.take_off_route()
    db.session.commit()
    assert student.stage == Stage.NEEDS_ROUTE
    assert student.morning_route_id is None and student.evening_route_id is None
    assert student.joined_at == NOON  # still on Students, still paying from then
    assert student.waits_again
    assert not student.awaits_first_route  # not back on New applications
    student.place_on_route(NOON + timedelta(days=5))
    assert student.stage == Stage.ON_ROUTE and student.joined_at == NOON


def test_only_a_student_on_a_route_can_be_taken_off(app, application):
    with pytest.raises(NotOnRoute):
        application.take_off_route()
    application.accept(NOON)
    with pytest.raises(NotOnRoute):
        application.take_off_route()
    assert not application.waits_again


def test_the_database_refuses_a_route_for_a_student_not_on_one(app, application):
    application.accept(NOON)
    application.evening_route_id = db.session.scalar(db.select(Route.id).limit(1))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_a_dismissed_group_is_remembered_by_its_ids(app, accounts):
    db.session.add(DismissedGroup(group_id="amani+baraka"))
    db.session.commit()
    assert db.session.get(DismissedGroup, "amani+baraka").dismissed_at is not None
    db.session.add(DismissedGroup(group_id="amani+baraka"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
