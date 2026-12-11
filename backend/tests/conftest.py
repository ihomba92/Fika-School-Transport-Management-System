"""Test set-up: a real PostgreSQL database (fika_test), emptied before each test."""

from datetime import datetime

import pytest

from app import create_app
from app.extensions import db, limiter
from app.mail import outbox
from app.models import add_default_terms


@pytest.fixture(scope="session")
def app():
    app = create_app("testing")
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def clean_database(app):
    # Every database has the terms: the migration adds them (Module 7).
    add_default_terms()
    yield
    db.session.rollback()
    tables = ", ".join(table.name for table in db.metadata.sorted_tables)
    db.session.execute(db.text(f"TRUNCATE {tables} CASCADE"))
    db.session.commit()
    outbox.clear()
    limiter.reset()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def accounts(app):
    """The sample accounts, as in development (password Fika2026!)."""
    from app.cli import seed_sample_accounts

    seed_sample_accounts()


@pytest.fixture
def trip_times(app):
    """The school's four starting trip times, as the migration adds them."""
    from app.models import TripTime
    from app.models.fleet import STARTING_TRIP_TIMES

    for id_, name, run, starts_at, first, last in STARTING_TRIP_TIMES:
        db.session.add(
            TripTime(
                id=id_,
                name=name,
                run=run,
                starts_at=starts_at,
                first_grade=first,
                last_grade=last,
            )
        )
    db.session.commit()


WEB = {"X-Fika-Client": "web"}


def log_in(client, email="parent@example.com", password="Fika2026!"):
    """Logs in; returns the access token. The refresh cookie stays in `client`."""
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["accessToken"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# ── Live trips (Module 6): Peter Otieno's Wednesday ──────────────────────


class Clock:
    """A clock the tests move: Wednesday 2 Dec 2026, from 06:00."""

    def __init__(self):
        self.at = datetime.fromisoformat("2026-12-02T06:00:00+03:00")

    def __call__(self):
        return self.at

    def set(self, clock):
        hour, minute = map(int, clock.split(":"))
        self.at = self.at.replace(hour=hour, minute=minute)


@pytest.fixture
def clock(monkeypatch):
    from app.payments import settings
    from app.students import admin_students
    from app.students import routes as student_routes
    from app.trips import driver as driver_routes
    from app.trips import family, office, retention

    found = Clock()
    for module in (
        driver_routes,
        office,
        admin_students,
        family,
        retention,
        settings,
        student_routes,
    ):
        monkeypatch.setattr(module, "now", found)
    return found


@pytest.fixture
def peter(client, accounts, trip_times, clock):
    """The sample school with this week's Schedule, signed in as Peter
    Otieno, who drives Bus 03 on the Kilimani route."""
    from app.cli import (
        seed_sample_fleet,
        seed_sample_routes,
        seed_sample_students,
        seed_sample_week,
    )

    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(clock.at.date())
    return bearer(log_in(client, "driver@example.com"))


@pytest.fixture
def office_headers(client, peter):
    return bearer(log_in(client, "admin@example.com"))
