"""Fleet tables (api/openapi.yaml, Admin · Fleet): trip times, buses,
driver profiles, routes, stops and shifts."""

import enum
import uuid
from datetime import date, datetime, time

from flask import current_app
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    String,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, backref, mapped_column, relationship

from app.extensions import db

# School grades, youngest first. The order matters: a trip time covers every
# grade from `first_grade` to `last_grade`. Same list as the front end's
# GRADES in src/config/plans.js.
GRADES = [
    "PP1",
    "PP2",
    "Grade 1",
    "Grade 2",
    "Grade 3",
    "Grade 4",
    "Grade 5",
    "Grade 6",
    "Grade 7",
    "Grade 8",
    "Grade 9",
]

# One PostgreSQL enum type, shared by every table that stores a grade
# (students will use it too).
grade_type = Enum(*GRADES, name="grade")


class Run(str, enum.Enum):
    MORNING = "morning"  # a pickup: home to school
    EVENING = "evening"  # a drop-off: school to home


class TripTime(db.Model):
    """When the buses run on a school day, and which grades ride (FR-3.11).

    A child rides the pickup and the drop-off whose grades include theirs.
    Removing a trip time sets `removed_at` instead of deleting the row,
    because finished shifts keep pointing at it as a record.
    """

    __tablename__ = "trip_times"
    __table_args__ = (CheckConstraint("char_length(name) BETWEEN 1 AND 40", name="name_length"),)

    # Readable ids, like the front end's: "trip-senior-pickup", "trip-3f9a0c12".
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(40))
    run: Mapped[Run] = mapped_column(
        Enum(Run, name="trip_run", values_callable=lambda items: [i.value for i in items])
    )
    # When the run starts: the bus leaves its first stop (pickup) or the school (drop-off).
    starts_at: Mapped[time] = mapped_column(Time)
    first_grade: Mapped[str] = mapped_column(grade_type)
    last_grade: Mapped[str] = mapped_column(grade_type)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def to_dict(self):
        """The contract's TripTime."""
        return {
            "id": self.id,
            "name": self.name,
            "run": self.run.value,
            "time": self.starts_at.strftime("%H:%M"),
            "firstGrade": self.first_grade,
            "lastGrade": self.last_grade,
        }


# The school's trip times when Fika is first installed, the same as the
# front end's src/data/trip-times.js. The admin changes them in
# Schedule › Trip times. Used by the migration and by the tests.
STARTING_TRIP_TIMES = [
    ("trip-senior-pickup", "Senior pickup", Run.MORNING, time(6, 0), "Grade 4", "Grade 9"),
    ("trip-junior-pickup", "Junior pickup", Run.MORNING, time(8, 0), "PP1", "Grade 3"),
    ("trip-junior-dropoff", "Junior drop-off", Run.EVENING, time(14, 0), "PP1", "Grade 3"),
    ("trip-senior-dropoff", "Senior drop-off", Run.EVENING, time(15, 45), "Grade 4", "Grade 9"),
]


# ── Buses and drivers (Part 2) ────────────────────────────────────────────

SEATS_MIN = 14
SEATS_MAX = 70


class Bus(db.Model):
    """A school bus (FR-3.1, FR-3.9). It has no standing driver or route:
    the schedule gives it both for each shift (FR-3.2)."""

    __tablename__ = "buses"
    __table_args__ = (
        CheckConstraint(f"seats BETWEEN {SEATS_MIN} AND {SEATS_MAX}", name="seats_range"),
    )

    # "bus-09", following the number, like the front end's ids.
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    # "Bus 09": one higher than the highest so far (lib/fleet.js nextBusNumber).
    number: Mapped[str] = mapped_column(String(20), unique=True)
    # Always stored tidied, "KDA 482K", so the unique constraint also catches
    # "kda482k".
    plate: Mapped[str] = mapped_column(String(9), unique=True)
    # Seats for students, not counting the driver.
    seats: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def to_dict(self):
        """The contract's Bus."""
        return {"id": self.id, "number": self.number, "plate": self.plate, "seats": self.seats}


class DriverProfile(db.Model):
    """What a driver account has beyond a User: the licence and the photo
    parents see while the bus is on its way (FR-3.8). Only an admin changes
    them."""

    __tablename__ = "driver_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    licence: Mapped[str] = mapped_column(String(20))
    # The storage key from app/photos.py ("drivers/<hex>.webp"). Required for
    # new drivers; empty only for sample drivers seeded without a photo.
    photo_key: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user = relationship(
        "User", backref=backref("driver_profile", uselist=False, cascade="all, delete-orphan")
    )


# ── Routes and stops (Part 3) ─────────────────────────────────────────────


def school_stop(arrives_at):
    """The school as a route's last stop (FR-3.10). Not a table row: it comes
    from the settings, always with the id "school"."""
    config = current_app.config
    return {
        "id": "school",
        "name": config["SCHOOL_NAME"],
        "position": config["SCHOOL_POSITION"],
        "landmark": config["SCHOOL_DROP_OFF_NOTE"],
        "time": arrives_at.strftime("%H:%M"),
    }


class Route(db.Model):
    """A named list of stops in pickup order, ending at the school. Drop-offs
    run the same stops in reverse (lib/shifts.js runStops)."""

    __tablename__ = "routes"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 2 AND 60", name="name_length"),
        # "Kilimani route" and "kilimani route" are the same name.
        Index("uq_routes_name", text("lower(name)"), unique=True),
    )

    # "route-kilimani", "route-3f9a0c12", like the front end's ids.
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    # When a pickup reaches the school, on the times the stops are saved with.
    school_time: Mapped[time] = mapped_column(Time)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # The road the bus takes (Module 5, decided 9 Dec 2026): from the first
    # stop to the school, as [lat, lng] points, and the driving minutes of
    # each leg between consecutive stops (the last leg ends at the school).
    # Asked of the router when the stops change and kept here; empty when it
    # couldn't be reached, and the line is drawn straight. `road_key` says
    # which stops they were worked out for (app/routing.py).
    road_line: Mapped[list | None] = mapped_column(JSONB)
    leg_minutes: Mapped[list | None] = mapped_column(JSONB)
    road_key: Mapped[str | None] = mapped_column(String(64))

    stops = relationship(
        "Stop", order_by="Stop.position", cascade="all, delete-orphan", back_populates="route"
    )

    def to_dict(self):
        """The contract's Route: its stops, then the school, and the road
        line when it is known."""
        route = {
            "id": self.id,
            "name": self.name,
            "stops": [stop.to_dict() for stop in self.stops] + [school_stop(self.school_time)],
        }
        if self.road_line:
            route["line"] = self.road_line
        return route


class Stop(db.Model):
    """Where a bus picks up and drops off. Times are those of a pickup that
    starts at the first stop; other trip times move them (runStops)."""

    __tablename__ = "stops"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 2 AND 60", name="name_length"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        CheckConstraint("stretch >= 1", name="stretch_from_one"),
    )

    # "route-kilimani-3f9a0c12". Students will point at a stop by this id.
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    route_id: Mapped[str] = mapped_column(ForeignKey("routes.id", ondelete="CASCADE"), index=True)
    # 0, 1, 2 … in pickup order.
    position: Mapped[int]
    name: Mapped[str] = mapped_column(String(60))
    # Directions for the driver, such as "Opposite the Total petrol station".
    landmark: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    arrives_at: Mapped[time] = mapped_column(Time)
    # Which stretch of the route the stop is on: 1, 2 … A busy route is split
    # into stretches of stops, each with its own bus (decided 7 Dec 2026).
    # Stretches run in pickup order; a route with one stretch is all 1s.
    stretch: Mapped[int] = mapped_column(server_default="1", default=1)

    route = relationship("Route", back_populates="stops")

    def to_dict(self):
        """The contract's Stop."""
        stop = {
            "id": self.id,
            "name": self.name,
            "position": [self.latitude, self.longitude],
            "time": self.arrives_at.strftime("%H:%M"),
            "stretch": self.stretch,
        }
        if self.landmark:
            stop["landmark"] = self.landmark
        return stop


# ── Shifts (Part 4) ───────────────────────────────────────────────────────


class Shift(db.Model):
    """One bus on one trip time on one school day: who drives it and which
    route it runs (FR-3.2, FR-3.11). A bus with no row in a shift is shown
    empty. Finished shifts are kept as records of what happened."""

    __tablename__ = "shifts"
    __table_args__ = (
        UniqueConstraint("date", "trip_id", "bus_id", name="uq_shifts_bus"),
        # One bus per stretch of a route on a trip time (decided 7 Dec 2026).
        Index(
            "uq_shifts_route_stretch",
            "date",
            "trip_id",
            "route_id",
            "stretch",
            unique=True,
            postgresql_where=text("route_id IS NOT NULL"),
        ),
        CheckConstraint("stretch >= 1", name="stretch_from_one"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trip_times.id"))
    bus_id: Mapped[str] = mapped_column(ForeignKey("buses.id"))
    # Both may be empty: a bus kept spare, or planned without a driver yet.
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    route_id: Mapped[str | None] = mapped_column(ForeignKey("routes.id"))
    # The stretch of the route this bus runs; 1 for a route not split.
    stretch: Mapped[int] = mapped_column(server_default="1", default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def to_dict(self):
        """The contract's ShiftRow. Its id is readable, as the front end's:
        "2026-12-07-trip-senior-pickup-bus-03"."""
        day = self.date.isoformat()
        return {
            "id": f"{day}-{self.trip_id}-{self.bus_id}",
            "date": day,
            "tripId": self.trip_id,
            "busId": self.bus_id,
            "driverId": str(self.driver_id) if self.driver_id else None,
            "routeId": self.route_id,
            "stretch": self.stretch,
        }
