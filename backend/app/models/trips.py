"""Live trips (Module 6, decided 10 Dec 2026): a trip the driver started,
each child's mark on it, and who is absent for the day.

A trip is one shift row: a bus with a route on one trip time, on one day.
Saving the Schedule replaces its rows, so a trip is keyed by what the row
is (date, trip time, bus), the same as the row's readable id, never by the
row's number. The route, stretch and driver are copied when it starts, so
the record says what really ran."""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db


def _values(items):
    return [item.value for item in items]


class TripRunning(Exception):
    """The driver already has a trip running."""


class TripOver(Exception):
    """The trip has already ended."""


class MarkStep(str, enum.Enum):
    BOARDING = "boarding"  # the check at school before a drop-off leaves
    STOP = "stop"  # at the child's stop: picked up, dropped off or absent


class Mark(str, enum.Enum):
    PICKED_UP = "picked-up"
    DROPPED_OFF = "dropped-off"
    ABSENT = "absent"
    BOARDED = "boarded"
    MISSING = "missing"


# Which marks each step takes; the database refuses any other pair.
STEP_MARKS = {
    MarkStep.STOP: (Mark.PICKED_UP, Mark.DROPPED_OFF, Mark.ABSENT),
    MarkStep.BOARDING: (Mark.BOARDED, Mark.MISSING),
}


class AbsentAt(str, enum.Enum):
    PICKUP = "pickup"  # not at their stop in the morning
    BOARDING = "boarding"  # not there when the drop-off boarded at school


def trip_key(day, trip_time_id, bus_id):
    """The shift row's readable id, the contract's DriverTrip.id:
    "2026-12-10-trip-senior-pickup-bus-03"."""
    return f"{day.isoformat()}-{trip_time_id}-{bus_id}"


class Trip(db.Model):
    """A shift row's trip once something happened on it: the boarding check
    at school (a drop-off, before it leaves) or Start. A row with no Trip, or
    one with no `started_at`, hasn't started yet."""

    __tablename__ = "trips"
    __table_args__ = (
        UniqueConstraint("date", "trip_time_id", "bus_id", name="uq_trips_shift"),
        # One trip at a time for a driver (the contract's TRIP_RUNNING).
        Index(
            "uq_trips_running_driver",
            "driver_id",
            unique=True,
            postgresql_where=text("started_at IS NOT NULL AND ended_at IS NULL"),
        ),
        CheckConstraint(
            "ended_at IS NULL OR (started_at IS NOT NULL AND ended_at >= started_at)",
            name="ends_after_start",
        ),
        CheckConstraint("stretch >= 1", name="trip_stretch_from_one"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    trip_time_id: Mapped[str] = mapped_column(ForeignKey("trip_times.id"))
    bus_id: Mapped[str] = mapped_column(ForeignKey("buses.id"))
    # As the shift row was when the driver pressed Start.
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    route_id: Mapped[str] = mapped_column(ForeignKey("routes.id"))
    stretch: Mapped[int] = mapped_column(default=1)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    marks = relationship("TripMark", cascade="all, delete-orphan", back_populates="trip")

    @property
    def key(self):
        return trip_key(self.date, self.trip_time_id, self.bus_id)

    @property
    def is_running(self):
        return self.started_at is not None and self.ended_at is None

    @property
    def has_ended(self):
        return self.ended_at is not None

    def end(self, at):
        if self.has_ended:
            raise TripOver(self.key)
        self.ended_at = at

    def mark_of(self, student_id, step):
        return next((m for m in self.marks if m.student_id == student_id and m.step == step), None)

    def set_mark(self, student_id, step, mark, at):
        """Marks a child, or clears their mark with `mark` None (undo)."""
        if self.has_ended and step == MarkStep.STOP:
            raise TripOver(self.key)
        found = self.mark_of(student_id, step)
        if mark is None:
            if found is not None:
                self.marks.remove(found)
            return None
        if found is None:
            found = TripMark(student_id=student_id, step=step)
            self.marks.append(found)
        found.mark, found.marked_at = mark, at
        return found


class TripMark(db.Model):
    """One child's mark on a trip: at their stop, or at the boarding check."""

    __tablename__ = "trip_marks"
    __table_args__ = (
        CheckConstraint(
            "(step = 'stop' AND mark IN ('picked-up', 'dropped-off', 'absent'))"
            " OR (step = 'boarding' AND mark IN ('boarded', 'missing'))",
            name="mark_fits_step",
        ),
    )

    trip_id: Mapped[int] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), primary_key=True
    )
    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    step: Mapped[MarkStep] = mapped_column(
        Enum(MarkStep, name="mark_step", values_callable=_values), primary_key=True
    )
    mark: Mapped[Mark] = mapped_column(Enum(Mark, name="trip_mark", values_callable=_values))
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    trip = relationship("Trip", back_populates="marks")


class Absence(db.Model):
    """A child absent for the rest of a day (decided 10 Dec 2026): not at
    their stop in the morning, or missing when the drop-off boarded. The
    office can mark them present again; the row stays, with `cleared_at`,
    for the monthly reports (Module 9)."""

    __tablename__ = "absences"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    at: Mapped[AbsentAt] = mapped_column(Enum(AbsentAt, name="absent_at", values_callable=_values))
    # The trip it was marked on; kept if that trip's record is ever removed.
    trip_id: Mapped[int | None] = mapped_column(ForeignKey("trips.id", ondelete="SET NULL"))
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleared_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    trip = relationship("Trip")

    @property
    def is_absent(self):
        """Not expected on the bus for the rest of the day."""
        return self.cleared_at is None

    def clear(self, at, by):
        self.cleared_at, self.cleared_by = at, by

    def mark_again(self, at, where, trip_id):
        """Absent again after the office cleared it: a fresh absence."""
        self.at, self.trip_id, self.marked_at = where, trip_id, at
        self.cleared_at = self.cleared_by = None


class TripPosition(db.Model):
    """Where the bus was during a trip, as the driver's phone sent it every
    10-15 seconds (Module 6, Part 2). Kept 90 days (Part 3 prunes them).
    Only the office and the parents of children on that trip see them."""

    __tablename__ = "trip_positions"
    __table_args__ = (
        Index("ix_trip_positions_trip_recorded", "trip_id", "recorded_at"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_on_earth"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_on_earth"),
        CheckConstraint("accuracy IS NULL OR accuracy >= 0", name="accuracy_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    accuracy: Mapped[float | None] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    @property
    def position(self):
        return [self.latitude, self.longitude]


def latest_position(trip_id):
    """The trip's last position, or None before the first."""
    return db.session.scalar(
        db.select(TripPosition)
        .where(TripPosition.trip_id == trip_id)
        .order_by(TripPosition.recorded_at.desc())
        .limit(1)
    )


def trip_for_row(row):
    """A Trip for a shift row (fleet.Shift), not started yet: what the row
    says now. Start copies it again, so the record says what really ran."""
    return Trip(
        date=row.date,
        trip_time_id=row.trip_id,
        bus_id=row.bus_id,
        driver_id=row.driver_id,
        route_id=row.route_id,
        stretch=row.stretch,
    )


def start_trip(row, at, running=None, trip=None):
    """Starts the shift row's trip at `at`: `trip` if the boarding check
    made one, else a new one. `running` is the driver's trip already
    running, if any."""
    if trip is not None and trip.has_ended:
        raise TripOver(trip.key)
    if running is not None and running is not trip:
        raise TripRunning(running.key)
    trip = trip or trip_for_row(row)
    trip.driver_id, trip.route_id, trip.stretch = row.driver_id, row.route_id, row.stretch
    trip.started_at = at
    return trip


__all__ = [
    "AbsentAt",
    "Absence",
    "Mark",
    "MarkStep",
    "STEP_MARKS",
    "Trip",
    "TripMark",
    "TripOver",
    "TripPosition",
    "TripRunning",
    "latest_position",
    "start_trip",
    "trip_for_row",
    "trip_key",
]
