"""Routes and stops: the tables, the school as the last stop, and the sample routes."""

from datetime import time

import pytest
from sqlalchemy.exc import IntegrityError

from app.cli import seed_sample_fleet, seed_sample_routes
from app.config import _position
from app.extensions import db
from app.models import Route, Stop


def test_adds_the_seven_sample_routes_once(app):
    assert seed_sample_routes() == 7
    assert seed_sample_routes() == 0
    assert db.session.scalar(db.select(db.func.count()).select_from(Stop)) == 68


def test_a_route_ends_at_the_school(app):
    seed_sample_routes()
    kilimani = db.session.get(Route, "route-kilimani").to_dict()
    assert kilimani["name"] == "Kilimani route"
    assert len(kilimani["stops"]) == 13
    assert kilimani["stops"][0] == {
        "id": "depot",
        "name": "Kilimani depot",
        "position": [-1.302, 36.799],
        "time": "06:15",
        "stretch": 1,
    }
    assert kilimani["stops"][-1] == {
        "id": "school",
        "name": "Greenfield Academy",
        "position": [-1.2805, 36.769],
        "landmark": "Drop-off at main gate",
        "time": "07:41",
    }


def test_stops_come_in_pickup_order(app):
    route = Route(id="route-test", name="Test route", school_time=time(7, 0))
    place = {"latitude": -1.29, "longitude": 36.78}
    route.stops = [
        Stop(id="b", position=1, name="Second", arrives_at=time(6, 40), **place),
        Stop(id="a", position=0, name="First", arrives_at=time(6, 30), **place),
    ]
    db.session.add(route)
    db.session.commit()
    db.session.expire_all()
    stops = db.session.get(Route, "route-test").to_dict()["stops"]
    assert [s["id"] for s in stops] == ["a", "b", "school"]


def test_route_names_are_unique_whatever_the_capitals(app):
    seed_sample_routes()
    db.session.add(Route(id="route-copy", name="kilimani ROUTE", school_time=time(7, 0)))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_the_school_position_setting(monkeypatch):
    monkeypatch.setenv("SCHOOL_POSITION", "-1.25, 36.8")
    assert _position("SCHOOL_POSITION", None) == [-1.25, 36.8]
    monkeypatch.setenv("SCHOOL_POSITION", "")
    assert _position("SCHOOL_POSITION", [0, 0]) == [0, 0]


# ── The road (Module 5, Part 1) ───────────────────────────────────────────


def test_a_route_draws_its_road_once_it_is_known(app, trip_times):
    seed_sample_fleet()
    seed_sample_routes()
    route = db.session.get(Route, "route-kilimani")
    assert "line" not in route.to_dict()  # not asked yet: straight lines
    route.road_line = [[-1.302, 36.799], [-1.3, 36.79], [-1.2805, 36.769]]
    route.leg_minutes = [4.5, 7.0]
    route.road_key = "k" * 64
    db.session.commit()
    db.session.expire_all()
    saved = db.session.get(Route, "route-kilimani")
    assert saved.to_dict()["line"][1] == [-1.3, 36.79]
    assert saved.leg_minutes == [4.5, 7.0]
