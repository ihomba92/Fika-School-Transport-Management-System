"""Commands for the terminal: `flask seed`."""

import json
from datetime import datetime, time
from pathlib import Path

import click

from app.clock import now
from app.extensions import db
from app.fleet.shifts import school_week
from app.fleet.trip_times import NAIROBI
from app.models import (
    Bus,
    DriverProfile,
    Place,
    PlaceKind,
    Plan,
    Role,
    Route,
    Shift,
    Stage,
    Stop,
    Student,
    TripTime,
    User,
)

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


# The front end's sample week (src/data/sample-fleet.js): each bus on its
# route with its usual driver on every trip time. Bus 08 is kept spare.
SAMPLE_ROUTE_OF_BUS = {
    "bus-01": "route-lavington",
    "bus-02": "route-westlands",
    "bus-03": "route-kilimani",
    "bus-04": "route-south-c",
    "bus-05": "route-langata",
    "bus-06": "route-ruaka",
    "bus-07": "route-karen",
}


def seed_sample_week(today=None):
    """Saves the sample pattern for this school week where a shift row is
    missing; returns how many rows it added. Run again next week for that week."""
    today = today or now().astimezone(NAIROBI).date()
    drivers = {
        f"bus-{number.removeprefix('Bus ')}": _sample_driver_email(name)
        for number, _plate, _seats, name, _phone, _licence in SAMPLE_FLEET
    }
    driver_ids = dict(
        db.session.execute(
            db.select(User.email, User.id).where(User.email.in_(drivers.values()))
        ).all()
    )
    trip_ids = db.session.scalars(db.select(TripTime.id).where(TripTime.removed_at.is_(None))).all()
    added = 0
    for day in school_week(today):
        for trip_id in trip_ids:
            for bus_id, email in drivers.items():
                exists = db.session.scalar(
                    db.select(Shift.id).where(
                        Shift.date == day, Shift.trip_id == trip_id, Shift.bus_id == bus_id
                    )
                )
                if exists or db.session.get(Bus, bus_id) is None:
                    continue
                route_id = SAMPLE_ROUTE_OF_BUS.get(bus_id)
                db.session.add(
                    Shift(
                        date=day,
                        trip_id=trip_id,
                        bus_id=bus_id,
                        driver_id=driver_ids.get(email) if route_id else None,
                        route_id=route_id,
                    )
                )
                added += 1
    db.session.commit()
    return added


SAMPLE_STUDENTS_FILE = Path(__file__).parent / "sample_data" / "sample_students.json"


def _guardian(name, phone, by_phone, password_hash):
    """The parent account for a sample guardian, made once per phone number.
    Jane Mwangi is the sample parent account; the others get
    first.last.<last 4 digits>@example.com and the sample password."""
    user = by_phone.get(phone)
    if user is None:
        email = f"{name.lower().replace(' ', '.')}.{phone[-4:]}@example.com"
        user = db.session.scalar(db.select(User).where(User.email == email))
        if user is None:
            # The same password for every sample guardian, hashed once:
            # hashing it 186 times would take most of a minute.
            user = User(
                email=email,
                name=name,
                role=Role.PARENT,
                phone=phone,
                email_verified_at=now(),
                password_hash=password_hash,
            )
            db.session.add(user)
        by_phone[phone] = user
    return user


def _at_nairobi_noon(day):
    return datetime.fromisoformat(f"{day}T12:00:00+03:00") if day else None


def seed_sample_students():
    """Adds the front end's 188 sample students that aren't there yet, with
    their guardians' accounts; returns how many students it added."""
    by_phone = {
        u.phone: u
        for u in db.session.scalars(db.select(User).where(User.role == Role.PARENT))
        if u.phone
    }
    hasher = User()
    hasher.set_password(SAMPLE_PASSWORD)
    added = 0
    for sample in json.loads(SAMPLE_STUDENTS_FILE.read_text(encoding="utf-8"))["students"]:
        if db.session.get(Student, sample["id"]) is not None:
            continue
        guardian = sample["guardian"]
        parent = _guardian(guardian["name"], guardian["phone"], by_phone, hasher.password_hash)
        plan = Plan(sample["plan"])
        stage = Stage(sample["stage"])
        student = Student(
            id=sample["id"],
            parent=parent,
            name=sample["name"],
            grade=sample["grade"],
            plan=plan,
            stage=stage,
            morning_route_id=sample["morningRouteId"],
            evening_route_id=sample["eveningRouteId"],
            applied_at=_at_nairobi_noon(sample["submittedOn"]) or now(),
            decided_at=_at_nairobi_noon(sample["decidedOn"])
            or (now() if stage != Stage.APPLIED else None),
        )
        # On a route since they were accepted. The 6 accepted children
        # without a route wait on New applications for theirs (Part 4).
        if stage == Stage.ON_ROUTE:
            student.joined_at = student.decided_at
        # One place in the sample: the pickup, the drop-off, or both (the
        # same place), as the plan needs.
        where = sample["place"]
        for kind in [
            PlaceKind.PICKUP if run == "morning" else PlaceKind.DROPOFF for run in plan.runs
        ]:
            student.places.append(
                Place(
                    kind=kind,
                    address=where["address"],
                    landmark=where["landmark"],
                    latitude=where["position"][0],
                    longitude=where["position"][1],
                    stop_id=where["stopId"],
                )
            )
        db.session.add(student)
        added += 1
    db.session.commit()
    return added


def register_commands(app):
    @app.cli.command("seed")
    def seed():
        """Add the sample accounts, buses, drivers, routes, this week's shifts
        and students (password Fika2026!).
        Safe to run twice."""
        import os

        if os.environ.get("FIKA_ENV") == "production":
            raise click.ClickException("Sample accounts are for development only.")
        added = seed_sample_accounts()
        click.echo(f"Added {added} sample accounts. Password for all: {SAMPLE_PASSWORD}")
        buses, drivers = seed_sample_fleet()
        click.echo(f"Added {buses} sample buses and {drivers} driver profiles.")
        click.echo(f"Added {seed_sample_routes()} sample routes.")
        click.echo(f"Added {seed_sample_week()} shift rows for this school week.")
        click.echo(f"Added {seed_sample_students()} sample students.")

    @app.cli.command("prune")
    @click.option("--days", default=90, show_default=True, help="Keep positions this many days.")
    def prune(days):
        """Delete bus positions older than 90 days (decided 10 Dec 2026). Run
        it nightly; trips, marks and absences are kept for the reports."""
        from app.trips.retention import prune_positions

        removed = prune_positions(days)
        click.echo(f"Deleted {removed} positions older than {days} days.")

    @app.cli.command("roads")
    @click.option(
        "--all", "every", is_flag=True, help="Ask again even for routes that have a road."
    )
    def roads(every):
        """Ask the router for each route's road and time every stop from it
        (Module 5). One route a second; routes already up to date are skipped."""
        from app.models import Route
        from app.routing import refresh_road

        count = drawn = 0
        for route in db.session.scalars(db.select(Route).order_by(Route.name)):
            if every:
                route.road_key = None
            refresh_road(route)
            count += 1
            drawn += route.road_line is not None
            click.echo(
                f"{route.name}: "
                + ("road from the router" if route.road_line else "estimated, straight line")
                + f", reaches school {route.school_time.strftime('%H:%M')}"
            )
        db.session.commit()
        click.echo(f"{drawn} of {count} routes have a road from the router.")
