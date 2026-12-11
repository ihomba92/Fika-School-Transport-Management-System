"""Admin · Today: GET /admin/students and GET /admin/students/{id}
(Module 2, Part 3), on the sample school: 179 students on routes, 3
applications, and 6 accepted children waiting on their cards (Part 4)."""

from datetime import datetime

import pytest

from app.cli import (
    seed_sample_fleet,
    seed_sample_routes,
    seed_sample_students,
    seed_sample_week,
)
from app.extensions import db
from app.models import Stage, Student
from app.students import admin_students
from conftest import bearer, log_in
from contract import assert_matches_contract

LIST = "/api/v1/admin/students"


@pytest.fixture
def office(client, accounts, trip_times, app, tmp_path, monkeypatch):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    thursday = datetime.fromisoformat("2026-12-03T10:00:00+03:00")
    monkeypatch.setattr(admin_students, "now", lambda: thursday)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_students()
    # This week's Schedule: a student's bus comes from it (decided 7 Dec 2026).
    seed_sample_week(thursday.date())
    return bearer(log_in(client, "admin@example.com"))


def students(client, office, **query):
    response = client.get(LIST, query_string=query, headers=office)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def take_off(*student_ids):
    """Students taken off their route later (as Module 7 will for fees):
    still in Students, first in the list, needing a new route."""
    for student_id in student_ids:
        student = db.session.get(Student, student_id)
        student.stage = Stage.NEEDS_ROUTE
        student.morning_route_id = student.evening_route_id = None
    db.session.commit()


@pytest.mark.parametrize("path", [LIST, f"{LIST}/wanjiku"])
def test_only_the_office_sees_students(client, accounts, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers=bearer(log_in(client))).status_code == 403


# ── The list ──────────────────────────────────────────────────────────────


def test_the_first_page_of_every_student(client, office):
    response = client.get(LIST, headers=office)
    assert_matches_contract(response, "/admin/students")
    data = response.get_json()
    assert (data["matching"], data["total"], len(data["students"])) == (179, 179, 50)
    assert data["counts"] == {
        "onRoute": 179,
        "needsRoute": 0,
        "applications": 9,  # 3 to decide and 6 to place
        "flagged": 0,
        "plans": {"both": 151, "morning": 13, "evening": 15},
    }
    assert data["grades"][0] == "PP1" and data["grades"][-1] == "Grade 9"
    names = [r["name"] for r in data["routes"]]
    assert names == sorted(names, key=str.lower) and "Kilimani route" in names
    names = [s["name"] for s in data["students"]]
    assert names == sorted(names, key=str.lower)


def test_students_taken_off_a_route_come_first(client, office):
    take_off("wanjiku", "baraka")
    data = students(client, office)
    assert [s["id"] for s in data["students"][:2]] == ["baraka", "wanjiku"]
    assert data["counts"]["needsRoute"] == 2
    assert students(client, office, route="needs-route")["matching"] == 2


def test_a_student_names_their_route_bus_and_trips(client, office):
    wanjiku = students(client, office, search="Wanjiku Mwangi")["students"][0]
    assert wanjiku["guardian"] == {"name": "Jane Mwangi", "phone": "+254722118340"}
    assert wanjiku["morningRoute"] == {"id": "route-kilimani", "name": "Kilimani route"}
    assert wanjiku["morningBus"]["number"] == "Bus 03"
    assert wanjiku["morningTrip"]["id"] == "trip-senior-pickup"
    assert wanjiku["eveningTrip"]["id"] == "trip-senior-dropoff"
    # Billed for Term 1 · 2027 from Module 7: the first third is due 1 Jan.
    assert wanjiku["fees"] == {
        "status": "upcoming",
        "fee": 15000,
        "paid": 0,
        "balance": 15000,
        "amountDue": 5000,
        "dueDate": "2027-01-01",
    }
    assert wanjiku["isFlagged"] is False


def test_pages_of_ten(client, office):
    pages = [students(client, office, perPage=10, page=n)["students"] for n in (1, 2, 18)]
    assert [len(p) for p in pages] == [10, 10, 9]
    seen = [s["id"] for p in pages for s in p]
    assert len(set(seen)) == 29  # no student on two pages
    # Past the end: the last page, as the screen shows it.
    assert students(client, office, perPage=10, page=40)["students"] == pages[2]


def test_filters_narrow_matching_but_not_the_counts(client, office):
    data = students(client, office, grade="Grade 4", plan="both")
    assert 0 < data["matching"] < 179
    assert all(s["grade"] == "Grade 4" and s["plan"] == "both" for s in data["students"])
    assert data["total"] == 179 and data["counts"]["onRoute"] == 179

    # Accepted children waiting for a first route are on their cards, not here.
    assert students(client, office, route="needs-route")["matching"] == 0

    kilimani = students(client, office, route="route-kilimani", perPage=200)
    assert kilimani["matching"] > 0
    assert all(
        "route-kilimani" in (s["morningRouteId"], s["eveningRouteId"]) for s in kilimani["students"]
    )
    assert students(client, office, route="route-gone")["matching"] == 0
    assert students(client, office, fees="overdue")["matching"] == 0


def test_a_filter_the_screen_never_sends_is_422(client, office):
    response = client.get(LIST, query_string={"grade": "Grade 12"}, headers=office)
    assert response.status_code == 422
    assert response.get_json()["error"]["fields"] == {"grade": "Choose a grade from the list."}


# ── One student ───────────────────────────────────────────────────────────


def test_a_students_page(client, office, app):
    response = client.get(f"{LIST}/wanjiku", headers=office)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/students/{studentId}")
    data = response.get_json()

    assert data["student"]["name"] == "Wanjiku Mwangi"
    assert data["today"] == {
        "date": "2026-12-03",
        "absence": None,
        "ride": None,
        "trips": {
            "morning": data["student"]["morningTrip"],
            "evening": data["student"]["eveningTrip"],
        },
    }
    assert len(data["routeOptions"]) == 7
    assert data["week"] == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert len(data["shifts"]) == 5 * 4 * 8  # days × trip times × buses
    assert data["officePhone"] == app.config["OFFICE_PHONE"]

    bus_3 = next(b for b in data["busOptions"] if b["id"] == "bus-03")
    assert bus_3["load"]["trip-senior-pickup"] >= 1  # Wanjiku is one of them
    assert all(n <= bus_3["seats"] for n in bus_3["load"].values())
    # Every rider is counted once per run of their plan.
    on_bus_3 = [
        s
        for s in students(client, office, perPage=200)["students"]  # all 179
        if "bus-03" in (s["morningBusId"], s["eveningBusId"])
    ]
    pickups = sum(
        1 for s in on_bus_3
        if s["morningBusId"] == "bus-03" and s["morningTrip"]["id"] == "trip-senior-pickup"
    )  # fmt: skip
    assert bus_3["load"]["trip-senior-pickup"] == pickups


def test_a_child_waiting_for_a_route_has_no_route_yet(client, office):
    data = client.get(f"{LIST}/waiting-1", headers=office).get_json()
    assert data["student"]["stage"] == "needs-route"
    assert (data["student"]["morningRoute"], data["student"]["morningBus"]) == (None, None)


def test_an_application_is_not_a_student_yet(client, office):
    response = client.get(f"{LIST}/waiting-9", headers=office)
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "IS_APPLICATION"
    assert response.get_json()["error"]["message"] == (
        "This child is an application, not a student yet. See New applications."
    )


def test_an_unknown_student_is_404(client, office):
    response = client.get(f"{LIST}/nobody", headers=office)
    assert response.status_code == 404
    assert response.get_json()["error"]["message"] == "We could not find that student."
