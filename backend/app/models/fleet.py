"""Fleet tables (api/openapi.yaml, Admin · Fleet). Part 1: trip times."""

import enum
from datetime import datetime, time

from sqlalchemy import CheckConstraint, DateTime, Enum, String, Time, func
from sqlalchemy.orm import Mapped, mapped_column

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
