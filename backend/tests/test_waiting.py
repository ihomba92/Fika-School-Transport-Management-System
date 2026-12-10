"""Waiting for a route (Modules 4 and 5, Part 3): take off route, the
Routes page's groups, approving a group and dismissing one, on the sample
school on Thursday 3 Dec 2026.

The first Lavington children (bus-01-st1, -st2, -st3) live a few hundred
metres apart, each at their own stop: st1 shares Kileleshwa Rd with st10, st19 and st28,
st2 Mbaazi Ave with st11 (evening only), st3 Hatheru Rd with st12."""

from datetime import datetime

import pytest

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_students, seed_sample_week
from app.extensions import db
from app.models import DismissedGroup, PlaceKind, Stage, Stop, Student
from app.students import admin_students, waiting
from conftest import bearer, log_in
from contract import assert_matches_contract

API = "/api/v1/admin"
THURSDAY = datetime.fromisoformat("2026-12-03T10:00:00+03:00")
NEIGHBOURS = ["bus-01-st1", "bus-01-st2", "bus-01-st3"]


@pytest.fixture
def office(client, accounts, trip_times, monkeypatch):
    monkeypatch.setattr(admin_students, "now", lambda: THURSDAY)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    seed_sample_week(THURSDAY.date())
    return bearer(log_in(client, "admin@example.com"))


def take_off(client, office, student_id, status=204):
    response = client.post(f"{API}/students/{student_id}/take-off-route", headers=office)
    assert response.status_code == status, response.get_json()
    assert_matches_contract(response, "/admin/students/{studentId}/take-off-route", "post")
    return response.get_json()


def groups(client, office):
    response = client.get(f"{API}/placements", headers=office)
    assert response.status_code == 200, response.get_json()
    assert_matches_contract(response, "/admin/placements")
    return response.get_json()


def approve(client, office, student_ids, route_id="route-lavington", status=200):
    response = client.post(
        f"{API}/placements/approve",
        json={"studentIds": student_ids, "routeId": route_id},
        headers=office,
    )
    assert response.status_code == status, response.get_json()
    assert_matches_contract(response, "/admin/placements/approve", "post")
    return response.get_json()


def student(student_id):
    db.session.expire_all()
    return db.session.get(Student, student_id)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", f"{API}/students/bus-01-st1/take-off-route"),
        ("get", f"{API}/placements"),
        ("post", f"{API}/placements/approve"),
        ("post", f"{API}/placements/bus-01-st1/dismiss"),
    ],
)
def test_only_the_office_handles_waiting_students(client, accounts, method, path):
    assert getattr(client, method)(path).status_code == 401
    parent = bearer(log_in(client))
    assert getattr(client, method)(path, headers=parent).status_code == 403


# ── Take off route ────────────────────────────────────────────────────────


def test_taken_off_a_route_a_student_waits_with_their_pins(client, office):
    before = student("bus-01-st1").joined_at
    take_off(client, office, "bus-01-st1")
    lulu = student("bus-01-st1")
    assert lulu.stage == Stage.NEEDS_ROUTE
    assert lulu.morning_route_id is None and lulu.evening_route_id is None
    assert lulu.joined_at == before
    pickup = lulu.place(PlaceKind.PICKUP)
    assert pickup.address == "Kileleshwa Rd" and pickup.stop_id is None
    # Still on Students, as waiting.
    listed = client.get(f"{API}/students", query_string={"search": "Lulu"}, headers=office)
    assert "bus-01-st1" in [s["id"] for s in listed.get_json()["students"]]


def test_a_stop_goes_when_its_last_child_is_taken_off(client, office):
    # Kileleshwa Rd: st1, st10, st19 and st28 board there.
    take_off(client, office, "bus-01-st1")
    assert db.session.get(Stop, "route-lavington-s1") is not None
    for student_id in ("bus-01-st10", "bus-01-st19", "bus-01-st28"):
        take_off(client, office, student_id)
    db.session.expire_all()
    assert db.session.get(Stop, "route-lavington-s1") is None


def test_only_a_student_on_a_route_can_be_taken_off(client, office):
    take_off(client, office, "bus-01-st1")
    answer = take_off(client, office, "bus-01-st1", status=409)
    assert answer["error"]["code"] == "NOT_ON_ROUTE"
    assert answer["error"]["message"] == "Lulu isn't on a route. Reload to see the latest."
    assert take_off(client, office, "nobody", status=404)["error"]["code"] == "NOT_FOUND"


# ── The groups ────────────────────────────────────────────────────────────


def test_nobody_waits_on_the_sample_school(client, office):
    # The 6 accepted children never placed wait on New applications instead.
    answer = groups(client, office)
    assert answer["groups"] == []
    assert answer["waitingCount"] == 0 and answer["dismissedCount"] == 0


def test_neighbours_taken_off_make_one_group_with_their_old_route_first(client, office):
    for student_id in NEIGHBOURS:
        take_off(client, office, student_id)
    answer = groups(client, office)
    assert answer["waitingCount"] == 3
    [group] = answer["groups"]
    assert group["id"] == "bus-01-st1+bus-01-st2+bus-01-st3"
    assert [s["name"] for s in group["students"]] == ["Grace Ali", "Lulu Achieng", "Makena Maina"]
    assert group["spreadKm"] == 0.6
    assert not group["canFillBus"]
    best = group["options"][0]
    assert best["route"]["id"] == "route-lavington"
    assert best["fits"] and best["problem"] is None and best["warning"] is None
    assert best["newStops"] == 0  # each still has a stop by their pin
    assert sum(e["needs"] for e in best["seats"]) == sum(group["needs"].values())
    # The routes the group fits on come before those it doesn't.
    fits = [o["fits"] for o in group["options"]]
    assert fits == sorted(fits, reverse=True)


# ── Approving ─────────────────────────────────────────────────────────────


def test_approving_puts_the_whole_group_back_on_one_route(client, office):
    joined = {i: student(i).joined_at for i in NEIGHBOURS}
    for student_id in NEIGHBOURS:
        take_off(client, office, student_id)
    answer = approve(client, office, NEIGHBOURS)
    assert answer == {
        "route": {"id": "route-lavington", "name": "Lavington route"},
        "placed": 3,
        "newStops": 0,
    }
    for student_id in NEIGHBOURS:
        placed = student(student_id)
        assert placed.stage == Stage.ON_ROUTE
        assert placed.morning_route_id == placed.evening_route_id == "route-lavington"
        assert placed.joined_at == joined[student_id]
    assert student("bus-01-st1").place(PlaceKind.PICKUP).stop_id == "route-lavington-s1"
    assert groups(client, office)["groups"] == []


def test_a_group_on_another_route_gets_new_stops_by_their_pins(client, office):
    for student_id in NEIGHBOURS:
        take_off(client, office, student_id)
    answer = approve(client, office, NEIGHBOURS, route_id="route-kilimani")
    assert answer["newStops"] == 3
    lulu = student("bus-01-st1")
    stop = db.session.get(Stop, lulu.place(PlaceKind.PICKUP).stop_id)
    assert stop.route_id == "route-kilimani" and stop.name == "Kileleshwa Rd"


def test_a_group_with_a_student_no_longer_waiting_places_nobody(client, office):
    take_off(client, office, "bus-01-st1")
    answer = approve(client, office, ["bus-01-st1", "bus-01-st2"], status=409)
    assert answer["error"]["code"] == "NOT_WAITING"
    assert student("bus-01-st1").stage == Stage.NEEDS_ROUTE


def test_a_bus_without_room_for_the_group_places_nobody(client, office, monkeypatch):
    for student_id in NEIGHBOURS:
        take_off(client, office, student_id)
    counted = waiting.Board.__init__

    def every_bus_full(board):
        counted(board)
        for key in board.on_routes:
            board.loads[key] = 70  # more than any bus has seats

    monkeypatch.setattr(waiting.Board, "__init__", every_bus_full)

    best = groups(client, office)["groups"][0]["options"][0]
    assert not best["fits"] and best["problem"] == "BUS_FULL"
    assert best["seats"][0]["free"] == 0
    answer = approve(client, office, NEIGHBOURS, status=409)
    assert answer["error"]["code"] == "BUS_FULL"
    assert answer["error"]["message"].startswith("Bus ")
    assert all(student(i).stage == Stage.NEEDS_ROUTE for i in NEIGHBOURS)


def test_approving_checks_the_route_and_the_body(client, office):
    take_off(client, office, "bus-01-st1")
    answer = approve(client, office, ["bus-01-st1"], route_id="route-nowhere", status=404)
    assert answer["error"]["message"] == "We could not find that route."
    answer = approve(client, office, [], status=422)
    assert answer["error"]["fields"]["studentIds"] == "Choose at least one student."


# ── Dismissing ────────────────────────────────────────────────────────────


def test_a_dismissed_group_stays_hidden_until_it_changes(client, office):
    for student_id in NEIGHBOURS[:2]:
        take_off(client, office, student_id)
    group_id = groups(client, office)["groups"][0]["id"]
    for _ in range(2):  # twice is the same as once
        response = client.post(f"{API}/placements/{group_id}/dismiss", headers=office)
        assert response.status_code == 204
        assert_matches_contract(response, "/admin/placements/{groupId}/dismiss", "post")
    hidden = groups(client, office)
    assert hidden["groups"] == []
    assert hidden["waitingCount"] == 2 and hidden["dismissedCount"] == 1
    assert db.session.scalar(db.select(db.func.count()).select_from(DismissedGroup)) == 1

    take_off(client, office, NEIGHBOURS[2])  # a neighbour joins: a new group
    shown = groups(client, office)
    assert [g["id"] for g in shown["groups"]] == ["+".join(NEIGHBOURS)]
    assert shown["dismissedCount"] == 0


def test_a_group_id_the_page_never_shows_is_not_found(client, office):
    response = client.post(f"{API}/placements/b+a/dismiss", headers=office)
    assert response.status_code == 404
    assert_matches_contract(response, "/admin/placements/{groupId}/dismiss", "post")


def test_a_student_taken_off_still_shows_the_day_they_joined(client, office):
    take_off(client, office, "bus-01-st1")
    response = client.get(f"{API}/students/bus-01-st1", headers=office)
    assert_matches_contract(response, "/admin/students/{studentId}")
    lulu = response.get_json()["student"]
    assert lulu["stage"] == "needs-route" and lulu["joinedOn"]
    assert lulu["morningRoute"] is None and lulu["pickup"]["stopId"] is None
