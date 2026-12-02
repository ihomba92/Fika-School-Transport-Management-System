"""Commands for the terminal: `flask seed`."""

import json
from datetime import time
from pathlib import Path

import click

from app.clock import now
from app.extensions import db
from app.models import Bus, DriverProfile, Role, Route, Stop, User

# The same accounts as the front end's sample data (src/data/sample-accounts.js),
# so the end-to-end tests can log in to the real API. Development only.
SAMPLE_PASSWORD = "Fika2026!"
SAMPLE_ACCOUNTS = [
    ("admin@example.com", "Grace Wanjiru", Role.ADMIN, "+254709112200", True),
    ("driver@example.com", "Peter Otieno", Role.DRIVER, "+254711204551", True),
    ("parent@example.com", "Jane Mwangi", Role.PARENT, "+254722118340", True),
    ("new.parent@example.com", "Esther Mutiso", Role.PARENT, "+254733905112", False),
]


def seed_sample_accounts():
    added = 0
    for email, name, role, phone, verified in SAMPLE_ACCOUNTS:
        if db.session.scalar(db.select(User).where(User.email == email)):
            continue
        user = User(
            email=email,
            name=name,
            role=role,
            phone=phone,
            email_verified_at=now() if verified else None,
            consented_at=now(),
            consent_version="2026-11-27",
        )
        user.set_password(SAMPLE_PASSWORD)
        db.session.add(user)
        added += 1
    db.session.commit()
    return added


# The front end's sample fleet (src/data/sample-fleet.js): 8 buses and the
# driver each has this week. Peter Otieno is the sample driver account above;
# the others get name.surname@example.com and can log in with the same
# password. No photos: real drivers get one when the admin adds them.
SAMPLE_FLEET = [
    # bus, plate, seats, driver, phone, licence
    ("Bus 01", "KDA 214B", 40, "Mary Achieng", "+254722450118", "DL-0214-2017"),
    ("Bus 02", "KDB 771C", 33, "John Kamau", "+254733118402", "DL-0771-2016"),
    ("Bus 03", "KDA 482K", 40, "Peter Otieno", "+254711204551", "DL-0482-2019"),
    ("Bus 04", "KCZ 903M", 33, "Faith Njeri", "+254711560247", "DL-0903-2015"),
    ("Bus 05", "KDC 115P", 33, "Samuel Mutua", "+254700332190", "DL-0115-2020"),
    ("Bus 06", "KDB 330Q", 33, "Ann Wambui", "+254745902113", "DL-0330-2018"),
    ("Bus 07", "KDE 902L", 33, "David Kiplagat", "+254729660431", "DL-0902-2019"),
    ("Bus 08", "KDF 450T", 33, "Joseph Mwangi", "+254718225609", "DL-0450-2021"),
]


def _sample_driver_email(name):
    if name == "Peter Otieno":
        return "driver@example.com"
    return f"{name.lower().replace(' ', '.')}@example.com"


def seed_sample_fleet():
    """Adds the sample buses and drivers that aren't there yet; returns (buses, drivers)."""
    buses = drivers = 0
    for number, plate, seats, name, phone, licence in SAMPLE_FLEET:
        bus_id = f"bus-{number.removeprefix('Bus ')}"
        if db.session.get(Bus, bus_id) is None:
            db.session.add(Bus(id=bus_id, number=number, plate=plate, seats=seats))
            buses += 1
        email = _sample_driver_email(name)
        user = db.session.scalar(db.select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email, name=name, role=Role.DRIVER, phone=phone, email_verified_at=now()
            )
            user.set_password(SAMPLE_PASSWORD)
            db.session.add(user)
        if user.driver_profile is None:
            user.driver_profile = DriverProfile(licence=licence)
            drivers += 1
    db.session.commit()
    return buses, drivers


SAMPLE_ROUTES_FILE = Path(__file__).parent / "sample_data" / "sample_routes.json"


def seed_sample_routes():
    """Adds the front end's 7 sample routes that aren't there yet; returns how many."""
    added = 0
    for sample in json.loads(SAMPLE_ROUTES_FILE.read_text(encoding="utf-8"))["routes"]:
        if db.session.get(Route, sample["id"]) is not None:
            continue
        route = Route(
            id=sample["id"],
            name=sample["name"],
            school_time=time.fromisoformat(sample["schoolTime"]),
        )
        route.stops = [
            Stop(
                id=stop["id"],
                position=index,
                name=stop["name"],
                landmark=stop["landmark"],
                latitude=stop["position"][0],
                longitude=stop["position"][1],
                arrives_at=time.fromisoformat(stop["time"]),
            )
            for index, stop in enumerate(sample["stops"])
        ]
        db.session.add(route)
        added += 1
    db.session.commit()
    return added


def register_commands(app):
    @app.cli.command("seed")
    def seed():
        """Add the sample accounts, buses, drivers and routes (password Fika2026!).
        Safe to run twice."""
        import os

        if os.environ.get("FIKA_ENV") == "production":
            raise click.ClickException("Sample accounts are for development only.")
        added = seed_sample_accounts()
        click.echo(f"Added {added} sample accounts. Password for all: {SAMPLE_PASSWORD}")
        buses, drivers = seed_sample_fleet()
        click.echo(f"Added {buses} sample buses and {drivers} driver profiles.")
        click.echo(f"Added {seed_sample_routes()} sample routes.")
