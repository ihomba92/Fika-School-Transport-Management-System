"""Which bus a student boards (decided 7 Dec 2026): the Schedule's bus on
their route, on the stretch that holds their stop, that day."""

from datetime import date

import pytest

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.models import PlaceKind, Shift, Stop, Student
from app.students.buses import bus_of, route_buses
from app.students.routes import active_trips

THURSDAY = date(2026, 12, 3)
SATURDAY = date(2026, 12, 5)


@pytest.fixture
def school(app, accounts, trip_times):
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(THURSDAY)
    return db.session.get(Student, "wanjiku")  # Kilimani route, Bus 03, both runs


def test_a_student_boards_the_bus_on_their_route(school):
    buses = route_buses(THURSDAY)
    assert bus_of(school, "morning", active_trips(), buses) == "bus-03"
    assert bus_of(school, "evening", active_trips(), buses) == "bus-03"


def test_the_schedule_moving_a_bus_moves_its_riders(school):
    for shift in db.session.scalars(
        db.select(Shift).where(Shift.date == THURSDAY, Shift.route_id == "route-kilimani")
    ):
        shift.route_id = None  # Bus 03 goes spare…
    spare = db.session.scalar(
        db.select(Shift).where(
            Shift.date == THURSDAY, Shift.bus_id == "bus-08", Shift.trip_id == "trip-senior-pickup"
        )
    )
    spare.route_id = "route-kilimani"  # …and Bus 08 runs Kilimani
    db.session.commit()
    assert bus_of(school, "morning", active_trips(), route_buses(THURSDAY)) == "bus-08"


def test_a_day_without_a_schedule_uses_the_routes_usual_bus(school):
    assert bus_of(school, "morning", active_trips(), route_buses(SATURDAY)) == "bus-03"


def test_a_split_route_gives_each_stretch_its_bus(school):
    stop = school.place(PlaceKind.PICKUP).stop
    stop.stretch = 2  # Wanjiku's stop is on Kilimani's second stretch
    spare = db.session.scalar(
        db.select(Shift).where(
            Shift.date == THURSDAY, Shift.bus_id == "bus-08", Shift.trip_id == "trip-senior-pickup"
        )
    )
    spare.route_id, spare.stretch = "route-kilimani", 2
    db.session.commit()
    buses = route_buses(THURSDAY)
    assert bus_of(school, "morning", active_trips(), buses) == "bus-08"
    others = db.session.scalars(
        db.select(Stop).where(Stop.route_id == "route-kilimani", Stop.stretch == 1)
    ).all()
    assert others  # the rest of Kilimani still rides Bus 03


def test_no_route_no_bus(school):
    waiting = db.session.get(Student, "waiting-9")
    assert bus_of(waiting, "morning", active_trips(), route_buses(THURSDAY)) is None


def test_one_bus_per_stretch_of_a_route(school):
    spare = db.session.scalar(
        db.select(Shift).where(
            Shift.date == THURSDAY, Shift.bus_id == "bus-08", Shift.trip_id == "trip-senior-pickup"
        )
    )
    spare.route_id = "route-kilimani"  # stretch 1 already has Bus 03
    with pytest.raises(Exception, match="uq_shifts_route_stretch"):
        db.session.commit()
    db.session.rollback()
