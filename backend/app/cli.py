"""Commands for the terminal: `flask seed`."""

import click

from app.clock import now
from app.extensions import db
from app.models import Bus, DriverProfile, Role, User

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


def register_commands(app):
    @app.cli.command("seed")
    def seed():
        """Add the sample accounts, buses and drivers (password Fika2026!).
        Safe to run twice."""
        import os

        if os.environ.get("FIKA_ENV") == "production":
            raise click.ClickException("Sample accounts are for development only.")
        added = seed_sample_accounts()
        click.echo(f"Added {added} sample accounts. Password for all: {SAMPLE_PASSWORD}")
        buses, drivers = seed_sample_fleet()
        click.echo(f"Added {buses} sample buses and {drivers} driver profiles.")
