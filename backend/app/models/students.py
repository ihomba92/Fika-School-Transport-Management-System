"""Students and their places (api/openapi.yaml, Parent and Admin · Today;
FR-2.1 to FR-2.5)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.fleet import grade_type


def _values(items):
    return [item.value for item in items]


class Plan(str, enum.Enum):
    """Which runs a child rides (FR-2.4). One-way plans pay half."""

    BOTH = "both"  # morning pickup and evening drop-off
    MORNING = "morning"
    EVENING = "evening"

    @property
    def runs(self):
        return {"both": ["morning", "evening"], "morning": ["morning"], "evening": ["evening"]}[
            self.value
        ]


class Stage(str, enum.Enum):
    """Where a child is in Fika: an application, accepted and waiting for a
    route, on a route (fees apply), or declined with a reason."""

    APPLIED = "applied"
    NEEDS_ROUTE = "needs-route"
    ON_ROUTE = "on-route"
    DECLINED = "declined"


class AlreadyHandled(Exception):
    """The child isn't at the stage the change starts from: someone else
    decided first, or the screen is out of date."""


class NotAccepted(Exception):
    """Only an accepted student can be put on a route."""


class NotOnRoute(Exception):
    """Only a student on a route can be taken off it."""


class PlaceKind(str, enum.Enum):
    PICKUP = "pickup"  # where the morning run picks the child up
    DROPOFF = "dropoff"  # where the evening run drops them off


class Student(db.Model):
    """A child a parent added. Stays an application until the office accepts
    it. After that the parent can't change the name or grade, and can replace
    the photo once a year (decided 3 Dec 2026)."""

    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 2 AND 100", name="name_length"),
        CheckConstraint(
            "stage <> 'declined' OR decline_reason IS NOT NULL", name="declined_has_reason"
        ),
        # Only a declined child keeps a reason, and only an application
        # waiting for the office has no decision date.
        CheckConstraint(
            "stage = 'declined' OR decline_reason IS NULL", name="reason_only_when_declined"
        ),
        CheckConstraint(
            "(stage = 'applied') = (decided_at IS NULL)", name="decided_unless_applied"
        ),
        # On a route means placed at least once; only accepted students are.
        CheckConstraint("stage <> 'on-route' OR joined_at IS NOT NULL", name="on_route_has_joined"),
        CheckConstraint(
            "joined_at IS NULL OR stage IN ('needs-route', 'on-route')",
            name="joined_only_when_accepted",
        ),
        # A student waiting for a route has none: a new acceptance, or one
        # taken off their route (Modules 4 and 5, Part 3).
        CheckConstraint(
            "stage = 'on-route' OR (morning_route_id IS NULL AND evening_route_id IS NULL)",
            name="route_only_when_on_route",
        ),
    )

    # Readable ids, like the front end's: "wanjiku", "child-3f9a0c12".
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    # One parent account per child in version 1 (FR-2.1).
    parent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    grade: Mapped[str] = mapped_column(grade_type)
    plan: Mapped[Plan] = mapped_column(Enum(Plan, name="student_plan", values_callable=_values))
    stage: Mapped[Stage] = mapped_column(
        Enum(Stage, name="student_stage", values_callable=_values), index=True
    )
    decline_reason: Mapped[str | None] = mapped_column(String(500))
    # From app/photos.py ("children/<hex>.webp"). Required for a child a
    # parent adds; empty only for seeded sample students.
    photo_key: Mapped[str | None] = mapped_column(String(64))

    # The route for each run (Part 4). A run outside the plan stays empty.
    # A student never has a bus of their own (decided 7 Dec 2026): they
    # board the bus the Schedule has on their route, or on the stretch of it
    # that holds their stop, that day (app/students/buses.py).
    morning_route_id: Mapped[str | None] = mapped_column(ForeignKey("routes.id"), index=True)
    evening_route_id: Mapped[str | None] = mapped_column(ForeignKey("routes.id"), index=True)

    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # When the office accepted or declined the application.
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The first time the office put them on a route (Part 4). Until then an
    # accepted child waits on their application card, not in Students.
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last change of plan (FR-2.4) and of the pickup or drop-off places
    # (FR-2.2), each allowed once a month on its own (decided 3 Dec 2026).
    # The first plan and places don't count.
    plan_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    places_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last time the parent replaced the photo after acceptance, for "once
    # a year" (decided 3 Dec 2026). The first photo doesn't count.
    photo_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    parent = relationship("User")
    places = relationship("Place", cascade="all, delete-orphan", back_populates="student")

    def place(self, kind):
        return next((p for p in self.places if p.kind == kind), None)

    # ── The office's decision (Part 2) ──────────────────────────────────
    # applied ──accept──▶ needs-route        (Module 4 puts them on-route)
    # applied ──decline─▶ declined ──reopen──▶ applied
    #                     declined ──the parent saves the child──▶ applied

    def _expect(self, stage):
        if self.stage != stage:
            raise AlreadyHandled(self.id)

    def accept(self, at):
        self._expect(Stage.APPLIED)
        self.stage = Stage.NEEDS_ROUTE
        self.decided_at = at

    def decline(self, reason, at):
        self._expect(Stage.APPLIED)
        self.stage = Stage.DECLINED
        self.decline_reason = reason
        self.decided_at = at

    def reopen(self):
        """The office puts a declined child back in the list. It keeps the
        date the parent applied."""
        self._expect(Stage.DECLINED)
        self._undecide()

    def resubmit(self, at):
        """The parent saved a declined child: it goes back to the office as a
        new application, applied that day (decided 3 Dec 2026)."""
        self._expect(Stage.DECLINED)
        self._undecide()
        self.applied_at = at

    @property
    def awaits_first_route(self):
        """Accepted, never placed: still on the New applications screen."""
        return self.stage == Stage.NEEDS_ROUTE and self.joined_at is None

    def place_on_route(self, at):
        """The office saved their routes (Part 4). The first time, they join
        the Students list and start paying from that day (Module 7)."""
        if self.stage not in (Stage.NEEDS_ROUTE, Stage.ON_ROUTE):
            raise NotAccepted(self.id)
        self.stage = Stage.ON_ROUTE
        if self.joined_at is None:
            self.joined_at = at

    # ── Off a route and back (Modules 4 and 5, Part 3) ───────────────────
    # on-route ──take off──▶ needs-route (joined kept) ──approve a group──▶ on-route

    @property
    def waits_again(self):
        """Taken off a route: on Students as waiting, and in a group on the
        Routes page, not on New applications."""
        return self.stage == Stage.NEEDS_ROUTE and self.joined_at is not None

    def take_off_route(self):
        """The office (or, in Module 8, unpaid fees) takes them off their
        route. Their pins stay, so they can be grouped and placed again; the
        caller clears the routes and any stop left unused first
        (app/students/placing.py, leave_run)."""
        if self.stage != Stage.ON_ROUTE:
            raise NotOnRoute(self.id)
        self.morning_route_id = self.evening_route_id = None
        self.stage = Stage.NEEDS_ROUTE

    def _undecide(self):
        self.stage = Stage.APPLIED
        self.decline_reason = None
        self.decided_at = None


class DismissedGroup(db.Model):
    """A Routes page suggestion the office dismissed. The id is the group's
    student ids, sorted and joined with "+", so a group that gains or loses
    a child has a new id and shows again."""

    __tablename__ = "dismissed_groups"

    group_id: Mapped[str] = mapped_column(String(2000), primary_key=True)
    dismissed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    dismissed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class Place(db.Model):
    """A pickup or drop-off point (FR-2.2, FR-2.3): a map pin with a readable
    address and an optional landmark note."""

    __tablename__ = "places"
    __table_args__ = (
        CheckConstraint("char_length(address) BETWEEN 3 AND 200", name="address_length"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
    )

    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[PlaceKind] = mapped_column(
        Enum(PlaceKind, name="place_kind", values_callable=_values), primary_key=True
    )
    address: Mapped[str] = mapped_column(String(200))
    # "Blue gate opposite the shop".
    landmark: Mapped[str | None] = mapped_column(String(200))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    # The route stop for this place; chosen by the office (Module 4), and
    # cleared when the pin moves.
    stop_id: Mapped[str | None] = mapped_column(
        ForeignKey("stops.id", ondelete="SET NULL"), index=True
    )
    stop = relationship("Stop", lazy="joined")

    student = relationship("Student", back_populates="places")

    def to_dict(self):
        """The contract's Place."""
        place = {
            "address": self.address,
            "position": [self.latitude, self.longitude],
            "stopId": self.stop_id,
        }
        if self.landmark:
            place["landmark"] = self.landmark
        return place
