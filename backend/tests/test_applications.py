"""Admin · Today: GET /admin/applications, and Accept, Decline and Reopen
(Module 2, Part 2), with the parent sending a declined child again."""

import json
from datetime import datetime

import pytest
from test_parent_children import child_form, form_from, post, put

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students
from app.extensions import db
from app.models import Stage, Student, TripTime
from app.students import applications
from app.students import routes as student_routes
from conftest import bearer, log_in
from contract import assert_matches_contract

LIST = "/api/v1/admin/applications"


def action(student_id, verb):
    return f"{LIST}/{student_id}/{verb}"


@pytest.fixture
def clock(monkeypatch):
    """Sets the clock for both blueprints' modules, in Nairobi time."""

    def set_clock(day, time="12:00"):
        moment = datetime.fromisoformat(f"{day}T{time}:00+03:00")
        monkeypatch.setattr(applications, "now", lambda: moment)
        monkeypatch.setattr(student_routes, "now", lambda: moment)

    set_clock("2026-12-03")
    return set_clock


@pytest.fixture
def office(client, accounts, trip_times, clock, app, tmp_path):
    """The sample school: 3 applications, 6 accepted children waiting for a
    route, 179 on routes. Signed in as the admin."""
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    return bearer(log_in(client, "admin@example.com"))


def decline(client, office, student_id, reason="Our buses near you are full this term."):
    return client.post(action(student_id, "decline"), json={"reason": reason}, headers=office)


# ── Who may call ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", LIST), ("post", action("waiting-9", "accept")),
     ("post", action("waiting-9", "decline")), ("post", action("waiting-9", "reopen"))],
)  # fmt: skip
def test_only_the_office_decides(client, accounts, method, path):
    assert getattr(client, method)(path).status_code == 401
    parent = bearer(log_in(client))
    assert getattr(client, method)(path, headers=parent).status_code == 403


# ── GET /admin/applications ───────────────────────────────────────────────


def test_the_list_has_the_waiting_children_oldest_first(client, office):
    response = client.get(LIST, headers=office)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/applications")
    data = response.get_json()

    assert [a["id"] for a in data["pending"]] == ["waiting-7", "waiting-8", "waiting-9"]
    assert data["declined"] == []
    # Accepted, waiting on their cards for a first route (Part 4).
    assert [a["id"] for a in data["accepted"]] == [f"waiting-{n}" for n in range(1, 7)]
    assert data["needsRouteCount"] == 0
    assert data["today"] == "2026-12-03"

    dalia = data["pending"][2]
    assert dalia["name"] == "Dalia Wekesa"
    assert dalia["guardian"] == {"name": "Paul Wekesa", "phone": "+254706477019"}
    assert dalia["submittedOn"] == "2026-10-12"
    assert (dalia["decidedOn"], dalia["declineReason"]) == (None, None)
    assert dalia["pickup"]["address"] == "Ruaka, Nairobi"
    assert dalia["pickup"]["stopId"] is None
    assert dalia["trips"] == {
        "morning": {"name": "Senior pickup", "time": "06:00"},
        "evening": {"name": "Senior drop-off", "time": "15:45"},
    }
    baraka = data["pending"][0]  # PP1
    assert baraka["trips"]["morning"] == {"name": "Junior pickup", "time": "08:00"}


def test_a_grade_no_trip_time_covers_still_shows(client, office):
    # The office removes the Senior drop-off: Dalia's evening has no trip.
    db.session.get(TripTime, "trip-senior-dropoff").removed_at = datetime.now().astimezone()
    db.session.commit()
    dalia = client.get(LIST, headers=office).get_json()["pending"][2]
    assert dalia["trips"]["evening"] is None
    assert client.post(action("waiting-9", "accept"), headers=office).status_code == 200


# ── Accept ────────────────────────────────────────────────────────────────


def test_accepting_makes_a_student_who_needs_a_route(client, office):
    response = client.post(action("waiting-9", "accept"), headers=office)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/applications/{studentId}/accept", "post")
    assert response.get_json()["decidedOn"] == "2026-12-03"

    data = client.get(LIST, headers=office).get_json()
    assert [a["id"] for a in data["pending"]] == ["waiting-7", "waiting-8"]
    assert data["accepted"][-1]["id"] == "waiting-9"  # now waiting for a route
    assert db.session.get(Student, "waiting-9").stage == Stage.NEEDS_ROUTE


def test_the_second_decision_is_already_handled(client, office):
    client.post(action("waiting-9", "accept"), headers=office)
    for second in (client.post(action("waiting-9", "accept"), headers=office),
                   decline(client, office, "waiting-9")):  # fmt: skip
        assert second.status_code == 409
        assert second.get_json()["error"] == {
            "code": "ALREADY_HANDLED",
            "message": "This application has already been handled. Reload to see the latest.",
            "fields": None,
        }


def test_a_student_on_a_route_is_not_an_application(client, office):
    assert client.post(action("wanjiku", "accept"), headers=office).status_code == 409
    assert client.post(action("wanjiku", "reopen"), headers=office).status_code == 409


def test_an_unknown_child_is_404(client, office):
    response = client.post(action("nobody", "accept"), headers=office)
    assert response.status_code == 404
    assert response.get_json()["error"]["message"] == "We could not find that student."


# ── Decline and Reopen ────────────────────────────────────────────────────


def test_declining_keeps_the_reason_for_the_parent(client, office, clock):
    clock("2026-12-04", "01:30")  # the small hours: still the 4th in Nairobi
    response = decline(client, office, "waiting-8", "  We don't run a bus near Ruiru yet. ")
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/applications/{studentId}/decline", "post")
    declined = response.get_json()
    assert declined["declineReason"] == "We don't run a bus near Ruiru yet."
    assert declined["decidedOn"] == "2026-12-04"

    data = client.get(LIST, headers=office).get_json()
    assert [a["id"] for a in data["pending"]] == ["waiting-7", "waiting-9"]
    assert [a["id"] for a in data["declined"]] == ["waiting-8"]


def test_a_decline_needs_a_reason(client, office):
    for body in ({"reason": "   "}, {}):
        response = client.post(action("waiting-9", "decline"), json=body, headers=office)
        assert response.status_code == 422
        assert response.get_json()["error"]["fields"] == {"reason": "Give the parent a reason."}
    assert db.session.get(Student, "waiting-9").stage == Stage.APPLIED


def test_the_latest_decision_is_first_in_the_declined_list(client, office, clock):
    decline(client, office, "waiting-7")
    clock("2026-12-05")
    decline(client, office, "waiting-9")
    declined = client.get(LIST, headers=office).get_json()["declined"]
    assert [a["id"] for a in declined] == ["waiting-9", "waiting-7"]


def test_reopening_puts_it_back_where_it_was(client, office):
    decline(client, office, "waiting-8")
    response = client.post(action("waiting-8", "reopen"), headers=office)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/applications/{studentId}/reopen", "post")
    reopened = response.get_json()
    assert reopened["submittedOn"] == "2026-10-11"  # still waited since October
    assert (reopened["decidedOn"], reopened["declineReason"]) == (None, None)

    pending = client.get(LIST, headers=office).get_json()["pending"]
    assert [a["id"] for a in pending] == ["waiting-7", "waiting-8", "waiting-9"]
    # Only a declined child can be reopened.
    assert client.post(action("waiting-8", "reopen"), headers=office).status_code == 409


# ── The parent's side ─────────────────────────────────────────────────────


@pytest.fixture
def declined_child(client, office):
    """A child Jane Mwangi added, which the office declined."""
    jane = bearer(log_in(client))
    child = post(client, jane, child_form()).get_json()
    decline(client, office, child["id"], "The pickup point is too far from our routes.")
    return jane, child["id"]


def test_the_parent_sees_the_reason(client, declined_child):
    jane, child_id = declined_child
    child = client.get(f"/api/v1/parent/children/{child_id}", headers=jane).get_json()
    assert child["stage"] == "declined"
    assert child["declineReason"] == "The pickup point is too far from our routes."


def test_saving_a_declined_child_applies_again(client, office, declined_child, clock):
    jane, child_id = declined_child
    clock("2026-12-07")
    child = client.get(f"/api/v1/parent/children/{child_id}", headers=jane).get_json()
    # A declined child was never accepted: the name, grade and pin can all
    # change, with no monthly limits.
    nearer = {**child["pickup"], "position": [-1.2921, 36.7834]}
    response = put(client, jane, child_id, form_from(
        child, fullName="Amani W. Mwangi", grade="PP1",
        pickup=json.dumps(nearer), dropoff=json.dumps(nearer),
    ))  # fmt: skip
    assert response.status_code == 200
    again = response.get_json()
    assert again["stage"] == "applied"
    assert "declineReason" not in again

    pending = client.get(LIST, headers=office).get_json()["pending"]
    assert pending[-1]["id"] == child_id  # applied today: the newest
    assert pending[-1]["submittedOn"] == "2026-12-07"
    assert pending[-1]["name"] == "Amani W. Mwangi"
