"""Trips, marks and absences (Module 6, Part 1): the tables."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.models import (
    Absence,
    AbsentAt,
    Mark,
    MarkStep,
    Shift,
    Stage,
    Student,
    Trip,
    TripMark,
    TripOver,
    TripPosition,
    TripRunning,
    latest_position,
    start_trip,
    trip_key,
)

WEDNESDAY = date(2026, 12, 2)
SIX = datetime.fromisoformat("2026-12-02T06:00:00+03:00")


@pytest.fixture
def school(app, accounts, trip_times):
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(WEDNESDAY)


def driven_rows():
    """Two of Wednesday's rows with a driver and a route, for one driver."""
    rows = db.session.scalars(
        db.select(Shift)
        .where(Shift.date == WEDNESDAY, Shift.route_id.is_not(None), Shift.driver_id.is_not(None))
        .order_by(Shift.trip_id, Shift.bus_id)
    ).all()
    first = rows[0]
    return first, next(r for r in rows if r.driver_id == first.driver_id and r is not first)


def started(row, at=SIX):
    trip = start_trip(row, at)
    db.session.add(trip)
    db.session.commit()
    return trip


def a_student():
    return db.session.scalar(db.select(Student).where(Student.stage == Stage.ON_ROUTE).limit(1))


def test_a_trip_is_keyed_like_its_shift_row(app, school):
    row, _ = driven_rows()
    trip = started(row)
    assert trip.key == row.to_dict()["id"] == trip_key(WEDNESDAY, row.trip_id, row.bus_id)
    # What ran is kept, whatever the Schedule says later.
    assert (trip.route_id, trip.stretch, trip.driver_id) == (
        row.route_id,
        row.stretch,
        row.driver_id,
    )
    assert trip.is_running


def test_a_shift_row_starts_once(app, school):
    row, _ = driven_rows()
    started(row)
    db.session.add(start_trip(row, SIX + timedelta(minutes=5)))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_a_driver_runs_one_trip_at_a_time(app, school):
    first, second = driven_rows()
    running = started(first)
    with pytest.raises(TripRunning):
        start_trip(second, SIX, running=running)
    # The database holds the same line, whatever the code does.
    db.session.add(start_trip(second, SIX))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    running = db.session.get(Trip, running.id)
    running.end(SIX + timedelta(minutes=50))
    started(second, SIX + timedelta(minutes=55))


def test_an_ended_trip_stays_ended(app, school):
    row, _ = driven_rows()
    trip = started(row)
    trip.end(SIX + timedelta(minutes=40))
    with pytest.raises(TripOver):
        trip.end(SIX + timedelta(minutes=41))
    with pytest.raises(TripOver):
        trip.set_mark(a_student().id, MarkStep.STOP, Mark.PICKED_UP, SIX)


def test_marks_are_set_changed_and_undone(app, school):
    row, _ = driven_rows()
    trip = started(row)
    child = a_student().id
    trip.set_mark(child, MarkStep.STOP, Mark.ABSENT, SIX + timedelta(minutes=3))
    trip.set_mark(child, MarkStep.STOP, Mark.PICKED_UP, SIX + timedelta(minutes=4))
    db.session.commit()
    [mark] = db.session.scalars(db.select(TripMark)).all()
    assert (mark.mark, mark.marked_at) == (Mark.PICKED_UP, SIX + timedelta(minutes=4))
    trip.set_mark(child, MarkStep.STOP, None, SIX)
    db.session.commit()
    assert db.session.scalars(db.select(TripMark)).all() == []


def test_the_database_refuses_a_mark_the_step_cant_take(app, school):
    row, _ = driven_rows()
    trip = started(row)
    trip.marks.append(
        TripMark(
            student_id=a_student().id, step=MarkStep.BOARDING, mark=Mark.PICKED_UP, marked_at=SIX
        )  # fmt: skip
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_an_absence_lasts_the_day_until_the_office_clears_it(app, school, accounts):
    row, _ = driven_rows()
    trip = started(row)
    child = a_student().id
    absence = Absence(date=WEDNESDAY, student_id=child, at=AbsentAt.PICKUP, trip_id=trip.id,
                      marked_at=SIX)  # fmt: skip
    db.session.add(absence)
    db.session.commit()
    assert absence.is_absent
    absence.clear(SIX + timedelta(hours=2), None)
    assert not absence.is_absent
    absence.mark_again(SIX + timedelta(hours=9), AbsentAt.BOARDING, trip.id)
    db.session.commit()
    assert absence.is_absent and absence.at == AbsentAt.BOARDING
    # One row per child per day.
    db.session.expunge(absence)
    db.session.add(Absence(date=WEDNESDAY, student_id=child, at=AbsentAt.PICKUP, marked_at=SIX))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


# ── Positions (Part 2) ────────────────────────────────────────────────────


def test_a_trip_keeps_its_positions_and_knows_the_last(app, school):
    row, _ = driven_rows()
    trip = started(row)
    assert latest_position(trip.id) is None
    for minutes, lat in ((0, -1.29), (1, -1.30), (2, -1.31)):
        db.session.add(TripPosition(trip_id=trip.id, latitude=lat, longitude=36.78, accuracy=8,
                                    recorded_at=SIX + timedelta(minutes=minutes)))  # fmt: skip
    db.session.commit()
    last = latest_position(trip.id)
    assert last.position == [-1.31, 36.78] and last.received_at is not None


def test_a_position_off_the_globe_is_refused(app, school):
    row, _ = driven_rows()
    trip = started(row)
    db.session.add(TripPosition(trip_id=trip.id, latitude=91, longitude=36.78, recorded_at=SIX))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_positions_go_with_their_trip(app, school):
    row, _ = driven_rows()
    trip = started(row)
    db.session.add(TripPosition(trip_id=trip.id, latitude=-1.29, longitude=36.78, recorded_at=SIX))
    db.session.commit()
    db.session.delete(trip)
    db.session.commit()
    assert db.session.scalars(db.select(TripPosition)).all() == []
