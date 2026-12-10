"""The Students page's rules (Module 2, Part 3): the search and filters of
lib/student-filters.js, the order, the pages, and the riders per bus."""

import pytest

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students
from app.extensions import db
from app.models import Stage, Student, User
from app.students.listing import (
    bus_loads,
    filter_conditions,
    list_order,
    normalise,
    page_window,
    school_order,
)


def trip(id, run, first, last):
    return {"id": id, "run": run, "firstGrade": first, "lastGrade": last}


TRIPS = [
    trip("trip-senior-pickup", "morning", "Grade 4", "Grade 9"),
    trip("trip-junior-pickup", "morning", "PP1", "Grade 3"),
    trip("trip-junior-dropoff", "evening", "PP1", "Grade 3"),
    trip("trip-senior-dropoff", "evening", "Grade 4", "Grade 9"),
]


# ── Pure rules ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("typed", "searched"),
    [("Jane M", "janem"), ("0722 118", "722118"), ("  ", ""), (None, ""),
     ("Grade 4", "grade4"), ("0 Kamau", "0kamau")],
)  # fmt: skip
def test_the_search_ignores_spaces_case_and_a_leading_zero(typed, searched):
    assert normalise(typed) == searched


@pytest.mark.parametrize(
    ("page", "matching", "window"),
    [(1, 37, (0, 1)), (4, 37, (30, 4)), (9, 37, (30, 4)), (0, 37, (0, 1)), (3, 0, (0, 1))],
)
def test_a_page_past_the_end_shows_the_last_one(page, matching, window):
    assert page_window(page, 10, matching) == window


def test_grades_for_the_filter_are_in_school_order():
    assert school_order(["Grade 4", "PP2", "Grade 9", "Grade 4", "PP1"]) == [
        "PP1",
        "PP2",
        "Grade 4",
        "Grade 9",
    ]


def test_each_bus_counts_its_riders_per_trip_time():
    riders = [
        ("Grade 5", "both", "bus-03", "bus-03"),
        ("Grade 2", "both", "bus-03", "bus-07"),
        ("Grade 7", "morning", "bus-03", None),
        ("Grade 7", "evening", None, "bus-07"),
        ("Grade 1", "both", None, None),  # waiting for a route
        ("Grade 6", "morning", "bus-03", "bus-07"),  # stale evening bus: not a rider
    ]
    assert bus_loads(riders, TRIPS) == {
        "bus-03": {"trip-senior-pickup": 3, "trip-junior-pickup": 1, "trip-senior-dropoff": 1},
        "bus-07": {"trip-junior-dropoff": 1, "trip-senior-dropoff": 1},
    }


# ── The same rules in SQL, on the sample school ───────────────────────────


@pytest.fixture
def school(app, accounts, trip_times):
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()


def found(**filters):
    query = (
        db.select(Student.id)
        .join(User, Student.parent_id == User.id)
        .where(*filter_conditions(filters))
        .order_by(*list_order())
    )
    return db.session.scalars(query).all()


def test_only_accepted_students_are_listed(school):
    everyone = found()
    # 188 sample children less 3 applications and 6 accepted ones still
    # waiting on their cards for a first route (Part 4).
    assert len(everyone) == 179
    assert "waiting-9" not in everyone and "waiting-1" not in everyone


def test_waiting_for_a_route_first_then_a_to_z(school):
    taken_off = db.session.scalars(
        db.select(Student).where(Student.stage == Stage.ON_ROUTE).order_by(Student.id).limit(6)
    ).all()
    for student in taken_off:  # as Module 7 will for fees
        student.stage = Stage.NEEDS_ROUTE
        student.morning_route_id = student.evening_route_id = None
    db.session.commit()
    everyone = found()
    names = db.session.execute(
        db.select(Student.id, Student.name, Student.stage).where(Student.id.in_(everyone[:8]))
    ).all()
    by_id = {i: (n, s.value) for i, n, s in names}
    first = [by_id[i] for i in everyone[:8]]
    assert [s for _, s in first[:6]] == ["needs-route"] * 6
    assert [n for n, _ in first[:6]] == sorted(n for n, _ in first[:6])
    assert first[6][1] == "on-route"


@pytest.mark.parametrize(
    "search",
    ["wanjiku mwangi", "WanjikuMwangi", "Jane Mwangi", "0722 118 340", "+254722118340", "722118"],
)
def test_the_search_finds_a_child_by_name_or_guardian(school, search):
    assert "wanjiku" in found(search=search)


def test_the_search_treats_percent_and_underscore_as_letters(school):
    assert found(search="%") == []
    assert found(search="_") == []


def test_the_filters_combine(school):
    grade_4 = found(grade="Grade 4")
    morning = found(plan="morning")
    both = found(grade="Grade 4", plan="morning")
    assert set(both) == set(grade_4) & set(morning)
    assert found(route="needs-route") == []  # waiting for a first route: on their cards
    # Students are listed by route, morning or evening (10 Dec 2026).
    kilimani = found(route="route-kilimani")
    assert "wanjiku" in kilimani
    assert set(found(route="route-kilimani", grade="Grade 4")) == set(kilimani) & set(grade_4)
    assert found(route="route-gone") == []


def test_no_one_matches_a_fees_filter_before_module_7(school):
    assert found(fees="overdue") == []
    assert found(fees="paid") == []
