"""Accept and place (Module 2, Part 4): the accepted list on New
applications, the route choices for a card, and saving a placement, which
makes, shares and removes stops. On the sample school: 6 accepted children
in Kileleshwa wait on their cards (waiting-1 … waiting-6)."""

import json
from datetime import datetime

import pytest
from test_parent_children import form_from, put

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.models import Bus, Place, PlaceKind, Route, Shift, Stage, Stop, Student
from app.routing import refresh_road
from app.students import admin_students, applications
from app.students import routes as student_routes
from conftest import bearer, log_in
from contract import assert_matches_contract

STUDENTS = "/api/v1/admin/students"
APPLICATIONS = "/api/v1/admin/applications"
THURSDAY = datetime.fromisoformat("2026-12-03T10:00:00+03:00")


@pytest.fixture
def office(client, accounts, trip_times, app, tmp_path, monkeypatch):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    for module in (admin_students, applications, student_routes):
        monkeypatch.setattr(module, "now", lambda: THURSDAY)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(THURSDAY.date())
    return bearer(log_in(client, "admin@example.com"))


def options(client, office, student_id):
    response = client.get(f"{STUDENTS}/{student_id}/placement", headers=office)
    assert response.status_code == 200, response.get_json()
    return response.get_json()["runs"]


def assign(client, office, student_id, morning, evening):
    body = {
        "morning": {"routeId": morning} if morning else None,
        "evening": {"routeId": evening} if evening else None,
    }
    return client.put(f"{STUDENTS}/{student_id}/assignment", json=body, headers=office)


def timed_by_the_map(route_id):
    """The sample routes keep the times typed into the sample data; time
    them by the road first, as any change to their stops would (decided 9
    Dec 2026), so a test compares map times with map times."""
    refresh_road(db.session.get(Route, route_id))
    db.session.commit()
    return route_stops(route_id)


def route_stops(route_id):
    """[(id, time)] of a route's stops, in order, as saved."""
    route = db.session.get(Route, route_id)
    db.session.refresh(route)
    return [(s.id, s.arrives_at.strftime("%H:%M")) for s in route.stops]


# ── The accepted list ─────────────────────────────────────────────────────


def test_accepted_children_wait_on_their_cards_not_in_students(client, office):
    data = client.get(APPLICATIONS, headers=office).get_json()
    assert [a["id"] for a in data["accepted"]] == [f"waiting-{n}" for n in range(1, 7)]
    assert data["needsRouteCount"] == 0
    students = client.get(STUDENTS, headers=office).get_json()
    assert (students["matching"], students["total"]) == (179, 179)
    assert students["counts"]["applications"] == 9  # 3 to decide, 6 to place
    assert students["counts"]["needsRoute"] == 0


def test_accepting_puts_the_child_in_the_accepted_list(client, office):
    client.post(f"{APPLICATIONS}/waiting-9/accept", headers=office)
    accepted = client.get(APPLICATIONS, headers=office).get_json()["accepted"]
    assert accepted[-1]["id"] == "waiting-9"


# ── The choices ───────────────────────────────────────────────────────────


def test_nearest_routes_first_with_far_ones_warned(client, office):
    response = client.get(f"{STUDENTS}/waiting-2/placement", headers=office)
    assert_matches_contract(response, "/admin/students/{studentId}/placement")
    runs = response.get_json()["runs"]
    morning = runs["morning"]
    assert morning["trip"]["id"] == "trip-senior-pickup"  # Grade 4
    assert morning["place"]["address"] == "Kileleshwa, Nairobi"
    distances = [o["stop"]["metres"] for o in morning["options"]]
    assert distances == sorted(distances) and len(distances) == 7
    nearest, farthest = morning["options"][0], morning["options"][-1]
    assert nearest["warning"] is None and nearest["bus"]["number"].startswith("Bus ")
    assert farthest["warning"].endswith("from Tumaini's pickup point.")
    assert runs["evening"]["trip"]["id"] == "trip-senior-dropoff"


def test_an_application_has_no_choices_yet(client, office):
    response = client.get(f"{STUDENTS}/waiting-9/placement", headers=office)
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "NOT_ACCEPTED"


# ── Saving ────────────────────────────────────────────────────────────────


def test_placing_makes_a_stop_and_the_child_joins_students(client, office):
    nearest = options(client, office, "waiting-2")["morning"]["options"][0]
    route_id = nearest["route"]["id"]
    before = timed_by_the_map(route_id)

    response = assign(client, office, "waiting-2", route_id, route_id)
    assert response.status_code == 200, response.get_json()
    assert_matches_contract(response, "/admin/students/{studentId}/assignment", "put")
    student = response.get_json()
    assert student["stage"] == "on-route"
    assert student["morningRouteId"] == student["eveningRouteId"] == route_id
    assert student["morningBusId"] == nearest["bus"]["id"]

    tumaini = db.session.get(Student, "waiting-2")
    assert tumaini.joined_at == THURSDAY
    stop = tumaini.place(PlaceKind.PICKUP).stop
    after = route_stops(route_id)
    if nearest["stop"]["shared"]:
        assert after == before
    else:
        assert len(after) == len(before) + 1
        assert stop.name == "Kileleshwa"
        index = [i for i, _ in after].index(stop.id)
        # Forward from the start (decided 9 Dec 2026): the stops before it
        # keep their times; the ones after it come later.
        assert after[:index] == before[:index]
        assert all(a[1] > b[1] for a, b in zip(after[index + 1 :], before[index:], strict=True))
    # Same pin for pickup and drop-off: one stop for both runs.
    assert tumaini.place(PlaceKind.DROPOFF).stop_id == stop.id

    data = client.get(APPLICATIONS, headers=office).get_json()
    assert "waiting-2" not in [a["id"] for a in data["accepted"]]
    assert client.get(STUDENTS, headers=office).get_json()["total"] == 180


def test_a_pin_within_100_m_shares_the_stop(client, office):
    route_id = options(client, office, "waiting-2")["morning"]["options"][0]["route"]["id"]
    assign(client, office, "waiting-2", route_id, route_id)
    before = route_stops(route_id)
    tumaini_stop = db.session.get(Student, "waiting-2").place(PlaceKind.PICKUP).stop_id
    for place in db.session.get(Student, "waiting-3").places:  # 50 m from Tumaini
        place.latitude, place.longitude = -1.27725, 36.7855
    db.session.commit()

    assert assign(client, office, "waiting-3", route_id, route_id).status_code == 200
    assert db.session.get(Student, "waiting-3").place(PlaceKind.PICKUP).stop_id == tumaini_stop
    assert route_stops(route_id) == before


def test_moving_to_another_route_gives_the_old_one_its_times_back(client, office):
    choices = options(client, office, "waiting-2")["morning"]["options"]
    first, second = choices[0]["route"]["id"], choices[1]["route"]["id"]
    untouched = timed_by_the_map(first)
    assign(client, office, "waiting-2", first, first)
    assert assign(client, office, "waiting-2", second, second).status_code == 200
    assert route_stops(first) == untouched
    assert db.session.get(Student, "waiting-2").joined_at == THURSDAY


def test_a_full_bus_refuses(client, office):
    # Bus 01 carries 16 seniors in the sample week; make that every seat.
    option = next(
        o for o in options(client, office, "waiting-2")["morning"]["options"]
        if o["bus"] and o["bus"]["id"] == "bus-01"
    )  # fmt: skip
    assert option["bus"]["riders"] == 16
    db.session.get(Bus, "bus-01").seats = 16
    db.session.commit()
    route = option["route"]

    full = options(client, office, "waiting-2")["morning"]["options"]
    marked = next(o for o in full if o["route"]["id"] == route["id"])
    assert marked["busFull"] and marked["problem"]["code"] == "BUS_FULL"

    response = assign(client, office, "waiting-2", route["id"], route["id"])
    assert response.status_code == 409
    assert response.get_json()["error"] == {
        "code": "BUS_FULL",
        "message": f"Bus 01 on {route['name']} has no free seat on the senior pickup.",
        "fields": None,
    }
    assert db.session.get(Student, "waiting-2").stage == Stage.NEEDS_ROUTE


def test_a_route_without_a_bus_refuses(client, office):
    db.session.execute(
        db.update(Shift).where(Shift.route_id == "route-karen").values(route_id=None)
    )
    db.session.commit()
    response = assign(client, office, "waiting-2", "route-karen", "route-karen")
    assert response.status_code == 409
    assert response.get_json()["error"]["message"] == (
        "Karen route has no bus on the senior pickup. Give it one in the Schedule first."
    )


def test_every_run_of_the_plan_needs_a_route(client, office):
    response = assign(client, office, "waiting-2", "route-kilimani", None)
    assert response.status_code == 422
    assert response.get_json()["error"]["fields"] == {"evening": "Choose a route for the drop-off."}


def test_an_unknown_route_or_an_application(client, office):
    response = assign(client, office, "waiting-2", "route-nowhere", "route-nowhere")
    assert response.status_code == 404
    assert response.get_json()["error"]["message"] == "We could not find that route."
    response = assign(client, office, "waiting-9", "route-kilimani", "route-kilimani")
    assert response.status_code == 409
    assert response.get_json()["error"]["message"] == "Accept the application first."


# ── The parent moves a pin ────────────────────────────────────────────────


def test_a_moved_pin_gets_a_stop_on_the_same_route(client, office):
    jane = bearer(log_in(client))
    child = client.get("/api/v1/parent/children/wanjiku", headers=jane).get_json()
    old_stop = db.session.get(Student, "wanjiku").place(PlaceKind.PICKUP).stop_id
    moved = {**child["pickup"], "address": "Gitanga Rd, Lavington", "position": [-1.2805, 36.7745]}
    response = put(client, jane, "wanjiku", form_from(
        child, pickup=json.dumps(moved), dropoff=json.dumps(child["dropoff"]),
    ))  # fmt: skip
    assert response.status_code == 200, response.get_json()

    wanjiku = db.session.get(Student, "wanjiku")
    stop = wanjiku.place(PlaceKind.PICKUP).stop
    assert stop is not None and stop.route_id == "route-kilimani"
    assert stop.id != old_stop
    # The old stop stays: other Kilimani children use it.
    still_used = db.session.scalar(
        db.select(db.func.count()).select_from(Place).where(Place.stop_id == old_stop)
    )
    assert (db.session.get(Stop, old_stop) is not None) == bool(still_used)
