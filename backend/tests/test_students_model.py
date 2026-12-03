"""Students and places: the tables and the 188 sample students."""

import pytest
from sqlalchemy.exc import IntegrityError

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students
from app.extensions import db
from app.models import Place, PlaceKind, Plan, Role, Stage, Student, User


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
