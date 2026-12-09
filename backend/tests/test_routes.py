"""Admin · Fleet, routes: GET /admin/routes, GET /admin/routes/new,
GET /admin/routes/{routeId}, POST /admin/routes and PUT /admin/routes/{routeId}."""

from datetime import datetime

import pytest

from app.cli import seed_sample_fleet, seed_sample_routes
from app.extensions import db
from app.fleet import routes as fleet_routes
from app.models import Route, Stop
from conftest import bearer, log_in
from contract import assert_matches_contract

ROUTES = "/api/v1/admin/routes"
SCHOOL = {
    "id": "school",
    "name": "Greenfield Academy",
    "position": [-1.2805, 36.769],
    "landmark": "Drop-off at main gate",
}


@pytest.fixture
def admin(client, accounts, trip_times):
    """The sample admin, with the trip times, buses and 7 sample routes saved."""
    seed_sample_fleet()
    seed_sample_routes()
    return bearer(log_in(client, "admin@example.com"))


@pytest.fixture
def at_0630(monkeypatch):
    """06:30 in Nairobi: the senior pickup is on."""
    moment = datetime.fromisoformat("2026-12-02T06:30:00+03:00")
    monkeypatch.setattr(fleet_routes, "now", lambda: moment)


def stop(name, time, position=(-1.29, 36.78), id=None):
    sent = {"name": name, "landmark": "", "time": time, "position": list(position)}
    return {**sent, "id": id} if id else sent


NEW_ROUTE = {
    "name": "Kileleshwa route",
    "stops": [
        stop("Kileleshwa depot", "06:20", (-1.2805, 36.785)),
        stop("Mandera Rd", "06:30", (-1.2795, 36.778)),
    ],
    "schoolTime": "07:10",
}


# ── Who may call ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", ROUTES), ("get", f"{ROUTES}/new"), ("get", f"{ROUTES}/route-kilimani"),
     ("post", ROUTES), ("put", f"{ROUTES}/route-kilimani")],
)  # fmt: skip
def test_only_admins_see_and_change_routes(client, accounts, method, path):
    assert getattr(client, method)(path).status_code == 401
    parent = bearer(log_in(client))
    assert getattr(client, method)(path, headers=parent).status_code == 403


# ── GET /admin/routes ─────────────────────────────────────────────────────


def test_the_overview_lists_every_route_by_name(client, admin, at_0630):
    response = client.get(ROUTES, headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/routes")
    data = response.get_json()

    assert data["shift"] == {
        "date": "2026-12-02",
        "trip": {
            "id": "trip-senior-pickup",
            "name": "Senior pickup",
            "run": "morning",
            "time": "06:00",
            "firstGrade": "Grade 4",
            "lastGrade": "Grade 9",
        },
    }
    assert data["timesTrip"]["id"] == "trip-senior-pickup"
    assert [r["name"] for r in data["routes"]][:3] == [
        "Karen route",
        "Kilimani route",
        "Langata route",
    ]
    assert len(data["freeBuses"]) == 8  # no schedule yet: every bus is free


def test_a_route_shows_its_stops_on_the_pickup_and_suggests_a_bus(client, admin, at_0630):
    routes = client.get(ROUTES, headers=admin).get_json()["routes"]
    kilimani = next(r for r in routes if r["name"] == "Kilimani route")
    assert kilimani["buses"] == []
    assert kilimani["seats"] is None
    assert kilimani["fit"] == {"status": "no-bus", "used": 0, "share": None}
    # The smallest free bus seats everyone (nobody yet): a 33-seater.
    assert kilimani["suggestion"]["kind"] == "assign"
    assert kilimani["suggestion"]["bus"]["seats"] == 33
    # Stops on the 06:00 senior pickup: the depot (saved at 06:15) moves to 06:00.
    assert kilimani["stops"][0]["time"] == "06:00"
    assert kilimani["stops"][-1] == {**SCHOOL, "time": "07:26", "riders": []}


def test_on_a_drop_off_the_screen_shows_the_first_pickups_times(client, admin, monkeypatch):
    moment = datetime.fromisoformat("2026-12-02T14:30:00+03:00")
    monkeypatch.setattr(fleet_routes, "now", lambda: moment)
    data = client.get(ROUTES, headers=admin).get_json()
    assert data["shift"]["trip"]["id"] == "trip-junior-dropoff"
    assert data["timesTrip"]["id"] == "trip-senior-pickup"


# ── GET /admin/routes/new and /admin/routes/{routeId} ─────────────────────


def test_a_blank_route_has_one_stop_and_the_school(client, admin):
    response = client.get(f"{ROUTES}/new", headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/routes/new")
    assert response.get_json() == {
        "name": "",
        "stops": [
            {"name": "", "time": "06:15", "position": None, "studentCount": 0},
            {**SCHOOL, "time": "07:30", "studentCount": 0},
        ],
        "school": {"name": "Greenfield Academy", "position": [-1.2805, 36.769]},
    }


def test_one_route_for_the_editor(client, admin):
    response = client.get(f"{ROUTES}/route-kilimani", headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/routes/{routeId}")
    route = response.get_json()
    assert route["name"] == "Kilimani route"
    assert route["stops"][0] == {
        "id": "depot",
        "name": "Kilimani depot",
        "position": [-1.302, 36.799],
        "time": "06:15",
        "stretch": 1,
        "studentCount": 0,
    }
    assert route["stops"][-1]["id"] == "school"


def test_an_unknown_route(client, admin):
    response = client.get(f"{ROUTES}/route-nope", headers=admin)
    assert response.status_code == 404
    assert_matches_contract(response, "/admin/routes/{routeId}")
    assert response.get_json()["error"]["message"] == "We could not find that route."


# ── POST /admin/routes ────────────────────────────────────────────────────


def test_creates_a_route_ending_at_the_school(client, admin):
    response = client.post(ROUTES, json=NEW_ROUTE, headers=admin)
    assert response.status_code == 201
    assert_matches_contract(response, "/admin/routes", "post")
    route = response.get_json()
    assert route["id"].startswith("route-")
    assert route["name"] == "Kileleshwa route"
    assert [s["name"] for s in route["stops"]] == [
        "Kileleshwa depot",
        "Mandera Rd",
        "Greenfield Academy",
    ]
    assert route["stops"][0]["id"].startswith(f"{route['id']}-")
    # Times come from the map, not the 06:20 / 06:30 / 07:10 sent (decided 9
    # Dec 2026): a new route starts at 06:00 and each stop follows by road.
    times = [s["time"] for s in route["stops"]]
    assert times[0] == "06:00"
    assert times == sorted(times) and len(set(times)) == 3
    assert {k: v for k, v in route["stops"][-1].items() if k != "time"} == {
        k: v for k, v in SCHOOL.items() if k != "time"
    }


def test_route_names_are_unique_whatever_the_capitals(client, admin):
    response = client.post(ROUTES, json={**NEW_ROUTE, "name": "kilimani ROUTE"}, headers=admin)
    assert response.status_code == 409
    assert_matches_contract(response, "/admin/routes", "post")
    assert response.get_json()["error"] == {
        "code": "ROUTE_NAME_TAKEN",
        "message": "There is already a route called kilimani ROUTE.",
        "fields": None,
    }


def test_a_bad_route_gets_a_message_per_stop_field(client, admin):
    off_map = {**NEW_ROUTE, "stops": [stop("Depot", "06:20"), stop("Mandera Rd", "6pm")]}
    off_map["stops"][0]["position"] = None
    response = client.post(ROUTES, json=off_map, headers=admin)
    assert response.status_code == 422
    assert_matches_contract(response, "/admin/routes", "post")
    assert response.get_json()["error"]["fields"] == {
        "stops.0.position": "Place the stop on the map",
        "stops.1.time": "Use a time like 06:45",  # an older screen's time is still checked
    }


# ── PUT /admin/routes/{routeId} ───────────────────────────────────────────


def test_saving_keeps_changes_adds_and_removes_stops_by_id(client, admin):
    before = client.get(f"{ROUTES}/route-westlands", headers=admin).get_json()["stops"]
    first, second, third = before[0], before[1], before[2]
    sent = {
        "name": "Westlands route",
        "stops": [
            stop(first["name"], "06:25", first["position"], id=first["id"]),
            stop("New stop", "06:28"),
            # The second stop is left out: removed.
            stop("Renamed stop", third["time"], third["position"], id=third["id"]),
        ],
        "schoolTime": "07:15",
    }
    response = client.put(f"{ROUTES}/route-westlands", json=sent, headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/routes/{routeId}", "put")
    stops = response.get_json()["stops"]
    assert [s["name"] for s in stops] == [first["name"], "New stop", "Renamed stop", SCHOOL["name"]]
    assert stops[0]["id"] == first["id"]
    assert stops[2]["id"] == third["id"]
    assert stops[1]["id"].startswith("route-westlands-")
    assert db.session.get(Stop, second["id"]) is None
    # The 06:25 and 07:15 sent are ignored: the first stop keeps its start,
    # and every later time, the school's too, comes from the road.
    assert stops[0]["time"] == first["time"]
    times = [s["time"] for s in stops]
    assert times == sorted(times) and stops[-1]["time"] != "07:15"


def test_a_route_can_keep_its_own_name(client, admin):
    route = client.get(f"{ROUTES}/route-karen", headers=admin).get_json()
    sent = {
        "name": "Karen route",
        "stops": [
            stop(s["name"], s["time"], s["position"], id=s["id"]) for s in route["stops"][:-1]
        ],
        "schoolTime": route["stops"][-1]["time"],
    }
    assert client.put(f"{ROUTES}/route-karen", json=sent, headers=admin).status_code == 200


def test_an_id_from_another_route_makes_a_new_stop(client, admin):
    """Stops can't be moved between routes by sending their id."""
    sent = {**NEW_ROUTE, "name": "Karen route", "stops": [stop("Depot", "06:10", id="depot")]}
    response = client.put(f"{ROUTES}/route-karen", json=sent, headers=admin)
    assert response.get_json()["stops"][0]["id"] != "depot"
    assert db.session.get(Stop, "depot").route_id == "route-kilimani"


def test_a_stop_with_students_cant_be_removed(client, admin, monkeypatch):
    monkeypatch.setattr(fleet_routes, "students_at_stop", lambda stop_id: 3)
    response = client.put(f"{ROUTES}/route-westlands", json=NEW_ROUTE, headers=admin)
    assert response.status_code == 409
    assert_matches_contract(response, "/admin/routes/{routeId}", "put")
    error = response.get_json()["error"]
    assert error["code"] == "STOP_IN_USE"
    assert error["message"].startswith("Students are picked up at ")
    assert error["message"].endswith(". Move them to another stop before removing it.")
    assert db.session.get(Route, "route-westlands").name == "Westlands route"  # unchanged


def test_an_id_sent_twice_is_kept_once(client, admin):
    sent = {**NEW_ROUTE, "name": "Kilimani route", "stops": [
        stop("Depot", "06:15", id="depot"), stop("Depot again", "06:20", id="depot")]}  # fmt: skip
    stops = client.put(f"{ROUTES}/route-kilimani", json=sent, headers=admin).get_json()["stops"]
    assert stops[0]["id"] == "depot"
    assert stops[1]["id"].startswith("route-kilimani-")


def test_changing_an_unknown_route(client, admin):
    response = client.put(f"{ROUTES}/route-nope", json=NEW_ROUTE, headers=admin)
    assert response.status_code == 404
