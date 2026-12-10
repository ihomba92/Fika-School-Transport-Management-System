"""The child form and the decline reason: the cases of the front end's
src/lib/validation/child-schema.test.js, as the server receives them."""

import json

import pytest
from marshmallow import ValidationError
from test_photos import upload

from app.errors import _first_messages
from app.models.students import PlaceKind, Plan
from app.students.schemas import (
    ApproveGroupSchema,
    AssignmentSchema,
    ChildSchema,
    DeclineSchema,
    NewChildSchema,
    StudentFiltersSchema,
    check_runs,
    group_id_ok,
)

home = {
    "address": "Argwings Kodhek Rd, Kilimani",
    "landmark": "Green gate",
    "position": [-1.29, 36.78],
}
EMPTY_PLACE = {"address": "", "landmark": "", "position": None}


def form(**changes):
    """What the browser sends: text fields, and each place as a JSON part.
    The front end has already copied the pickup to the drop-off when they
    are the same place."""
    values = {
        "fullName": "Baraka Mwangi",
        "grade": "Grade 1",
        "plan": "both",
        "pickup": json.dumps(home),
        "dropoff": json.dumps(home),
    }
    values.update(changes)
    return {k: v for k, v in values.items() if v is not None}


def problems(values, schema=ChildSchema):
    with pytest.raises(ValidationError) as caught:
        schema().load(values)
    return _first_messages(caught.value.messages)


def test_accepts_a_both_ways_child_with_both_places():
    child = ChildSchema().load(form())
    assert child["full_name"] == "Baraka Mwangi"
    assert child["plan"] == Plan.BOTH
    assert child["photo"] is None  # left out on an edit: keep the saved one
    assert child["places"] == {PlaceKind.PICKUP: home, PlaceKind.DROPOFF: home}


def test_needs_a_separate_drop_off_point_when_it_differs_from_pickup():
    assert set(problems(form(dropoff=json.dumps(EMPTY_PLACE)))) == {
        "dropoff.address",
        "dropoff.position",
    }


def test_drops_the_drop_off_point_on_a_morning_only_plan():
    child = ChildSchema().load(form(plan="morning", dropoff=json.dumps(EMPTY_PLACE)))
    assert list(child["places"]) == [PlaceKind.PICKUP]


def test_needs_only_a_drop_off_point_on_an_evening_only_plan():
    child = ChildSchema().load(form(plan="evening", pickup=None))
    assert list(child["places"]) == [PlaceKind.DROPOFF]


def test_asks_for_the_pin_when_only_the_address_is_typed():
    assert problems(form(pickup=json.dumps({**home, "position": None}))) == {
        "pickup.position": "Place the pin on the map"
    }


def test_reports_a_missing_pickup_point_together_with_a_missing_name():
    assert problems(form(fullName="", pickup=json.dumps(EMPTY_PLACE))) == {
        "fullName": "Enter your child's full name",
        "pickup.address": "Type the street, estate or building",
        "pickup.position": "Place the pin on the map",
    }


def test_a_new_child_needs_a_photo_and_the_rest_is_still_checked(app):
    assert set(problems(form(pickup=None), NewChildSchema)) == {
        "photo",
        "pickup.address",
        "pickup.position",
    }
    child = NewChildSchema().load({**form(), "photo": upload()})
    assert child["photo"][:4] == b"RIFF"  # the cleaned WebP


def test_explains_a_missing_name_grade_and_plan():
    assert problems(form(fullName=" ", grade="", plan="weekends")) == {
        "fullName": "Enter your child's full name",
        "grade": "Choose a grade",
        "plan": "Choose a transport plan",
    }


def test_long_directions_and_broken_json():
    assert problems(form(pickup=json.dumps({**home, "landmark": "x" * 201}))) == {
        "pickup.landmark": "Keep directions under 200 characters"
    }
    assert set(problems(form(pickup="{not json"))) == {"pickup.address", "pickup.position"}


def test_a_decline_needs_a_reason():
    assert DeclineSchema().load({"reason": " Our buses don't reach Ruiru yet. "}) == {
        "reason": "Our buses don't reach Ruiru yet."
    }
    assert problems({"reason": "  "}, DeclineSchema) == {"reason": "Give the parent a reason."}
    assert problems({}, DeclineSchema) == {"reason": "Give the parent a reason."}
    assert problems({"reason": 42}, DeclineSchema) == {"reason": "Give the parent a reason."}
    assert DeclineSchema().load({"reason": "x" * 500})["reason"] == "x" * 500
    assert problems({"reason": "x" * 501}, DeclineSchema) == {
        "reason": "Keep the reason to 500 characters or fewer."
    }
    # Only the reason is read: anything else the browser sends is ignored.
    assert DeclineSchema().load({"reason": "Too far.", "stage": "on-route"}) == {
        "reason": "Too far."
    }


# ── The Students page's query (Part 3) ────────────────────────────────────


def test_no_query_means_every_student_first_page():
    assert StudentFiltersSchema().load({}) == {
        "search": "",
        "grade": "all",
        "plan": "all",
        "route": "all",
        "fees": "all",
        "page": 1,
        "perPage": 50,
    }


def test_the_query_arrives_as_text():
    # Query strings are text: numbers are read from it, empty values are "all".
    loaded = StudentFiltersSchema().load(
        {"search": " Jane ", "grade": "Grade 4", "plan": "", "route": "route-kilimani",
         "page": "3", "perPage": "10", "sort": "name"}
    )  # fmt: skip
    assert loaded == {
        "search": "Jane",
        "grade": "Grade 4",
        "plan": "all",
        "route": "route-kilimani",
        "fees": "all",
        "page": 3,
        "perPage": 10,
    }


def test_a_removed_route_finds_no_one_rather_than_failing():
    assert StudentFiltersSchema().load({"route": "route-gone"})["route"] == "route-gone"


@pytest.mark.parametrize(
    ("query", "problem"),
    [
        ({"grade": "Grade 12"}, {"grade": "Choose a grade from the list."}),
        ({"plan": "weekends"}, {"plan": "Choose a plan from the list."}),
        ({"fees": "late"}, {"fees": "Choose a fees status from the list."}),
        ({"page": "0"}, {"page": "Choose a page from 1 up."}),
        ({"page": "two"}, {"page": "Choose a page from 1 up."}),
        ({"perPage": "500"}, {"perPage": "Show between 1 and 200 students a page."}),
        ({"search": "x" * 101}, {"search": "Keep the search to 100 characters or fewer."}),
    ],
)
def test_a_value_the_page_never_sends_is_refused(query, problem):
    assert problems(query, StudentFiltersSchema) == problem


# ── Putting a student on a route (Part 4) ─────────────────────────────────


def test_an_assignment_is_a_route_per_run():
    loaded = AssignmentSchema().load(
        {"morning": {"routeId": " route-kilimani "}, "evening": {"routeId": "route-ruaka"}}
    )
    assert loaded == {"morning": "route-kilimani", "evening": "route-ruaka"}


def test_none_null_and_empty_are_no_route():
    loaded = AssignmentSchema().load({"morning": None, "evening": {"routeId": ""}})
    assert loaded == {"morning": None, "evening": None}


def test_a_bus_from_an_older_screen_is_ignored():
    # The Schedule decides the bus (decided 7 Dec 2026).
    loaded = AssignmentSchema().load(
        {"morning": {"routeId": "route-kilimani", "busId": "bus-08"}, "evening": None}
    )
    assert loaded == {"morning": "route-kilimani", "evening": None}


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ({"evening": None}, {"morning": "Choose a pickup route, or none."}),
        ({"morning": None}, {"evening": "Choose a drop-off route, or none."}),
        ({"morning": "route-kilimani", "evening": None},
         {"morning": "Choose a route from the list, or none."}),
        ({"morning": {"routeId": 7}, "evening": None},
         {"morning": "Choose a route from the list, or none."}),
    ],
)  # fmt: skip
def test_an_assignment_the_screen_never_sends_is_refused(body, problem):
    assert problems(body, AssignmentSchema) == problem


def test_each_run_of_the_plan_needs_a_route():
    with pytest.raises(ValidationError) as refused:
        check_runs("both", {"morning": "route-kilimani", "evening": None})
    assert refused.value.messages == {"evening": "Choose a route for the drop-off."}
    with pytest.raises(ValidationError) as refused:
        check_runs("morning", {"morning": None, "evening": None})
    assert refused.value.messages == {"morning": "Choose a route for the pickup."}


def test_a_run_outside_the_plan_is_ignored():
    chosen = {"morning": "route-kilimani", "evening": "route-ruaka"}
    assert check_runs("morning", chosen) == {"morning": "route-kilimani", "evening": None}


# ── Approving a waiting group (Modules 4 and 5, Part 3) ───────────────────


def test_a_group_is_its_students_and_one_route():
    body = {"studentIds": ["amani", "baraka"], "routeId": " route-kilimani "}
    assert ApproveGroupSchema().load(body) == {
        "studentIds": ["amani", "baraka"],
        "routeId": "route-kilimani",
    }


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ({"routeId": "route-kilimani"}, {"studentIds": "Choose at least one student."}),
        ({"studentIds": [], "routeId": "route-kilimani"},
         {"studentIds": "Choose at least one student."}),
        ({"studentIds": ["amani", "amani"], "routeId": "route-kilimani"},
         {"studentIds": "Each student can be placed once."}),
        ({"studentIds": [f"c{i}" for i in range(201)], "routeId": "route-kilimani"},
         {"studentIds": "Place 200 students or fewer at a time."}),
        ({"studentIds": "amani", "routeId": "route-kilimani"},
         {"studentIds": "Choose students from the list."}),
        ({"studentIds": ["amani"]}, {"routeId": "Choose a route."}),
        ({"studentIds": ["amani"], "routeId": "  "}, {"routeId": "Choose a route from the list."}),
        ({"studentIds": ["amani"], "routeId": "r" * 41},
         {"routeId": "Choose a route from the list."}),
    ],
)  # fmt: skip
def test_a_group_the_screen_never_sends_is_refused(body, problem):
    assert problems(body, ApproveGroupSchema) == problem


def test_the_old_bus_and_stop_are_ignored():
    # Before 7 Dec the screen sent a bus and a stop; the route decides both now.
    body = {"studentIds": ["amani"], "routeId": "route-kilimani", "busId": "bus-01",
            "stopId": "stop-a"}  # fmt: skip
    assert ApproveGroupSchema().load(body) == {"studentIds": ["amani"], "routeId": "route-kilimani"}


def test_a_dismissed_group_id_is_sorted_ids_joined_with_plus():
    assert group_id_ok("amani+baraka")
    assert group_id_ok("zuri")
    assert not group_id_ok("")
    assert not group_id_ok("baraka+amani")  # not sorted: no group the page showed
    assert not group_id_ok("amani+amani")
    assert not group_id_ok("amani++baraka")
    assert not group_id_ok("x" * 41)
    assert not group_id_ok("+".join(f"child-{i:05d}" for i in range(200)))  # over 2000
