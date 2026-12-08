"""Shifts: the table, the school week, and the sample week."""

from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_week
from app.extensions import db
from app.fleet.shifts import school_week
from app.models import Shift, User


def test_a_school_week_is_monday_to_friday():
    wednesday = date(2026, 12, 2)
    assert school_week(wednesday) == [
        date(2026, 11, 30),
        date(2026, 12, 1),
        date(2026, 12, 2),
        date(2026, 12, 3),
        date(2026, 12, 4),
    ]
    # A weekend day gives the week that has just ended, as in the front end.
    assert school_week(date(2026, 12, 6))[0] == date(2026, 11, 30)


@pytest.fixture
def sample_week(app, accounts, trip_times):
    seed_sample_fleet()
    seed_sample_routes()
    return seed_sample_week(date(2026, 12, 2))


def test_the_sample_week_puts_each_bus_on_its_route_every_trip(app, sample_week):
    # 5 days × 4 trip times × 8 buses.
    assert sample_week == 160
    assert seed_sample_week(date(2026, 12, 2)) == 0

    peter = db.session.scalar(db.select(User).where(User.email == "driver@example.com"))
    row = db.session.scalar(
        db.select(Shift).where(
            Shift.date == date(2026, 12, 3),
            Shift.trip_id == "trip-senior-pickup",
            Shift.bus_id == "bus-03",
        )
    )
    assert row.to_dict() == {
        "id": "2026-12-03-trip-senior-pickup-bus-03",
        "date": "2026-12-03",
        "tripId": "trip-senior-pickup",
        "busId": "bus-03",
        "driverId": str(peter.id),
        "routeId": "route-kilimani",
        "stretch": 1,
    }


def test_bus_08_is_kept_spare(app, sample_week):
    spare = db.session.scalars(db.select(Shift).where(Shift.bus_id == "bus-08")).all()
    assert len(spare) == 20
    assert {(row.driver_id, row.route_id) for row in spare} == {(None, None)}


def test_a_bus_has_one_row_per_shift(app, sample_week):
    db.session.add(Shift(date=date(2026, 12, 3), trip_id="trip-senior-pickup", bus_id="bus-03"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
