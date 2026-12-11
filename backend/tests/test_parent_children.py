"""Parent: GET /parent/family, POST /parent/children, and GET and PUT
/parent/children/{childId}, with the limits decided on 3 Dec 2026."""

import io
import json
from datetime import date, datetime

import pytest
from PIL import Image

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.models import Student
from app.students import routes as student_routes
from conftest import bearer, log_in
from contract import assert_matches_contract

FAMILY = "/api/v1/parent/family"
CHILDREN = "/api/v1/parent/children"
HOME = {
    "address": "Mandera Rd, Kileleshwa",
    "landmark": "Blue gate",
    "position": [-1.2795, 36.778],
}


@pytest.fixture
def clock(monkeypatch):
    """Sets the clock, in Nairobi time. Starts on 3 Dec 2026 at noon."""

    def set_clock(day, time="12:00"):
        moment = datetime.fromisoformat(f"{day}T{time}:00+03:00")
        monkeypatch.setattr(student_routes, "now", lambda: moment)

    set_clock("2026-12-03")
    return set_clock


@pytest.fixture
def parent(client, accounts, trip_times, clock, app, tmp_path):
    """Jane Mwangi, the sample parent, with Wanjiku and Baraka saved.
    Photos go to a temporary folder."""
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    # The week of 3 Dec: a child's bus comes from the Schedule (decided 7 Dec 2026).
    seed_sample_week(date(2026, 12, 3))
    return bearer(log_in(client))


def jpeg():
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "teal").save(buffer, "JPEG")
    buffer.seek(0)
    return (buffer, "child.jpg")


def child_form(photo=True, **changes):
    values = {
        "fullName": "Amani Mwangi",
        "grade": "PP2",
        "plan": "both",
        "pickup": json.dumps(HOME),
        "dropoff": json.dumps(HOME),
    }
    if photo:
        values["photo"] = jpeg()
    values.update(changes)
    return {k: v for k, v in values.items() if v is not None}


def form_from(child, **changes):
    """The Edit child form as the screen fills it from a saved child."""
    values = {
        "fullName": child["name"],
        "grade": child["grade"],
        "plan": child["plan"],
        "pickup": json.dumps(child["pickup"]) if child["pickup"] else None,
        "dropoff": json.dumps(child["dropoff"]) if child["dropoff"] else None,
    }
    values.update(changes)
    return {k: v for k, v in values.items() if v is not None}


def post(client, headers, values):
    return client.post(CHILDREN, data=values, headers=headers, content_type="multipart/form-data")


def put(client, headers, child_id, values):
    return client.put(f"{CHILDREN}/{child_id}", data=values, headers=headers,
                      content_type="multipart/form-data")  # fmt: skip


def get_child(client, headers, child_id):
    return client.get(f"{CHILDREN}/{child_id}", headers=headers).get_json()


# ── Who may call ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("method", "path"), [("get", FAMILY), ("post", CHILDREN),
                                              ("get", f"{CHILDREN}/wanjiku")])  # fmt: skip
def test_only_parents_see_their_children(client, accounts, method, path):
    assert getattr(client, method)(path).status_code == 401
    admin = bearer(log_in(client, "admin@example.com"))
    assert getattr(client, method)(path, headers=admin).status_code == 403


# ── GET /parent/family ────────────────────────────────────────────────────


def test_the_home_page_has_the_family_term_and_children(client, parent):
    response = client.get(FAMILY, headers=parent)
    assert response.status_code == 200
    assert_matches_contract(response, "/parent/family")
    family = response.get_json()

    assert family["parent"]["name"] == "Jane Mwangi"
    assert family["term"]["id"] == "2027-1"  # in the holiday, the next term (11 Dec 2026)
    assert family["today"] == "2026-12-03"
    assert [c["name"] for c in family["children"]] == ["Wanjiku Mwangi", "Baraka Mwangi"]
    # Wanjiku both ways and Baraka one way, for Term 1 · 2027 (Module 7).
    assert family["totals"] == {"fee": 22500, "paid": 0, "balance": 22500}
    assert family["unreadCount"] == 0

    wanjiku = family["children"][0]
    assert wanjiku["stage"] == "on-route"
    assert wanjiku["pickupTrip"] == {"name": "Senior pickup", "time": "06:00"}
    assert wanjiku["dropoffTrip"] == {"name": "Senior drop-off", "time": "15:45"}
    assert wanjiku["morningBus"]["number"] == "Bus 03"
    assert wanjiku["pickup"]["stopId"] == "s8"
    assert wanjiku["activeRun"] is None
    assert wanjiku["fees"]["status"] == "upcoming"
    assert wanjiku["fees"]["dueDate"] == "2027-01-01"

    baraka = family["children"][1]  # Grade 1, morning only
    assert baraka["pickupTrip"] == {"name": "Junior pickup", "time": "08:00"}
    assert baraka["dropoff"] is None and baraka["dropoffTrip"] is None


# ── POST /parent/children ─────────────────────────────────────────────────


def test_adding_a_child_makes_an_application(client, parent):
    response = post(client, parent, child_form())
    assert response.status_code == 201
    assert_matches_contract(response, "/parent/children", "post")
    child = response.get_json()
    assert child["id"].startswith("child-")
    assert child["stage"] == "applied"
    assert "/photos/children/" in child["photoUrl"]
    assert child["pickup"] == {**HOME, "stopId": None}
    assert child["morningBus"] is None and child["pickupTrip"] is None

    names = [c["name"] for c in client.get(FAMILY, headers=parent).get_json()["children"]]
    assert names[-1] == "Amani Mwangi"


def test_a_new_child_needs_a_photo_and_a_pin(client, parent):
    no_pin = json.dumps({**HOME, "position": None})
    response = post(client, parent, child_form(photo=False, pickup=no_pin))
    assert response.status_code == 422
    assert_matches_contract(response, "/parent/children", "post")
    assert response.get_json()["error"]["fields"] == {
        "photo": "Add a recent photo",
        "pickup.position": "Place the pin on the map",
    }


# ── GET /parent/children/{childId} ────────────────────────────────────────


def test_a_parent_sees_only_their_own_children(client, parent):
    response = client.get(f"{CHILDREN}/wanjiku", headers=parent)
    assert response.status_code == 200
    assert_matches_contract(response, "/parent/children/{childId}")

    someone_else = client.get(f"{CHILDREN}/bus-01-st1", headers=parent)
    assert someone_else.status_code == 404
    assert someone_else.get_json()["error"]["message"] == "We could not find that child."


# ── PUT: while the child is an application ────────────────────────────────


def test_an_application_can_be_corrected_freely(client, parent):
    child = post(client, parent, child_form()).get_json()
    for grade, plan in [("PP1", "morning"), ("Grade 1", "both")]:
        changed = put(client, parent, child["id"], form_from(child, grade=grade, plan=plan,
                      fullName="Amani W. Mwangi", dropoff=json.dumps(HOME)))  # fmt: skip
        assert changed.status_code == 200
    assert changed.get_json()["grade"] == "Grade 1"


# ── PUT: after acceptance ─────────────────────────────────────────────────


def test_name_and_grade_are_locked_after_acceptance(client, parent):
    wanjiku = get_child(client, parent, "wanjiku")
    response = put(client, parent, "wanjiku", form_from(wanjiku, grade="Grade 5"))
    assert response.status_code == 409
    assert response.get_json()["error"] == {
        "code": "DETAILS_LOCKED",
        "message": "Wanjiku's name and grade can't be changed after the office has accepted "
        "them. Ask the transport office to correct them.",
        "fields": None,
    }


def test_saving_without_changes_uses_no_limit(client, parent):
    wanjiku = get_child(client, parent, "wanjiku")
    for _ in range(2):
        assert put(client, parent, "wanjiku", form_from(wanjiku)).status_code == 200
    saved = db.session.get(Student, "wanjiku")
    assert saved.plan_changed_at is None and saved.places_changed_at is None


def test_the_plan_changes_once_a_month(client, parent, clock):
    wanjiku = get_child(client, parent, "wanjiku")
    response = put(client, parent, "wanjiku", form_from(wanjiku, plan="morning", dropoff=None))
    assert response.status_code == 200
    assert_matches_contract(response, "/parent/children/{childId}", "put")
    child = response.get_json()
    assert child["plan"] == "morning"
    assert child["dropoff"] is None
    assert child["eveningBusId"] is None and child["eveningRouteId"] is None
    assert child["morningBusId"] == "bus-03"  # the run she keeps

    clock("2026-12-20")
    both_ways = form_from(child, plan="both", dropoff=json.dumps(child["pickup"]))
    again = put(client, parent, "wanjiku", both_ways)
    assert again.status_code == 409
    assert again.get_json()["error"]["code"] == "CHANGE_LIMIT"
    assert again.get_json()["error"]["message"] == (
        "You changed Wanjiku's plan on 3 Dec 2026. You can change it again from 3 Jan 2027."
    )

    clock("2027-01-03")
    later = put(client, parent, "wanjiku", both_ways)
    assert later.status_code == 200


def test_places_have_their_own_month_and_a_moved_pin_gets_a_new_stop(client, parent, clock):
    wanjiku = get_child(client, parent, "wanjiku")
    moved = {**wanjiku["pickup"], "position": [-1.2905, 36.781]}
    response = put(client, parent, "wanjiku", form_from(wanjiku, pickup=json.dumps(moved)))
    child = response.get_json()
    # Moved: a stop on the same route by the new pin, shared or new (Part 4).
    assert child["pickup"]["stopId"] not in (None, "s8")
    assert child["morningRouteId"] == "route-kilimani"
    assert child["dropoff"]["stopId"] == "s8"  # not moved: keeps its stop

    clock("2026-12-10")
    # The plan can still change this month…
    plan = put(client, parent, "wanjiku", form_from(child, plan="morning", dropoff=None))
    assert plan.status_code == 200
    # …but the places can't.
    child = plan.get_json()
    new_address = json.dumps({**child["pickup"], "address": "Yaya Centre"})
    again = put(client, parent, "wanjiku", form_from(child, pickup=new_address))
    assert again.status_code == 409
    assert again.get_json()["error"]["message"] == (
        "You changed Wanjiku's pickup or drop-off on 3 Dec 2026. "
        "You can change them again from 3 Jan 2027."
    )


def test_the_photo_is_replaced_once_a_year(client, parent, clock):
    wanjiku = get_child(client, parent, "wanjiku")
    first = put(client, parent, "wanjiku", {**form_from(wanjiku), "photo": jpeg()})
    assert first.status_code == 200
    assert "/photos/children/" in first.get_json()["photoUrl"]

    clock("2027-06-01")
    again = put(client, parent, "wanjiku", {**form_from(wanjiku), "photo": jpeg()})
    assert again.status_code == 409
    assert again.get_json()["error"] == {
        "code": "PHOTO_LIMIT",
        "message": "You replaced Wanjiku's photo on 3 Dec 2026. "
        "You can replace it again from 3 Dec 2027.",
        "fields": None,
    }


def test_a_refused_change_changes_nothing(client, parent, clock):
    wanjiku = get_child(client, parent, "wanjiku")
    put(client, parent, "wanjiku", form_from(wanjiku, plan="morning", dropoff=None))
    clock("2026-12-10")
    child = get_child(client, parent, "wanjiku")
    moved = {**child["pickup"], "position": [-1.3, 36.79]}
    refused = put(client, parent, "wanjiku", form_from(child, plan="both", pickup=json.dumps(moved),
                  dropoff=json.dumps(moved)))  # fmt: skip
    assert refused.status_code == 409  # the plan's month isn't over
    assert get_child(client, parent, "wanjiku")["pickup"]["position"] == child["pickup"]["position"]


# ── What the Home page loads from later modules ───────────────────────────


def test_the_term_for_the_child_form(client, parent):
    response = client.get("/api/v1/parent/term", headers=parent)
    assert response.status_code == 200
    assert_matches_contract(response, "/parent/term")
    assert response.get_json()["fee"] == 15000


def test_until_their_modules_exist_there_are_no_notifications_or_trips(client, parent):
    notifications = client.get("/api/v1/parent/notifications", headers=parent)
    assert notifications.status_code == 200
    assert_matches_contract(notifications, "/parent/notifications")
    assert notifications.get_json() == []
    assert client.post("/api/v1/parent/notifications/read", headers=parent).status_code == 204
    assert client.get("/api/v1/parent/trip", headers=parent).status_code == 204
    assert client.get("/api/v1/parent/trip/status", headers=parent).status_code == 204
