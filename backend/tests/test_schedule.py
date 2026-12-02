"""Admin · Fleet, the schedule: GET /admin/schedule, PUT and copy one shift,
and what Drivers & buses and Routes show from the shift on now."""

from datetime import date, datetime

import pytest

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_week
from app.extensions import db
from app.fleet import routes as fleet_routes
from app.models import Shift, User
from conftest import bearer, log_in
from contract import assert_matches_contract

SCHEDULE = "/api/v1/admin/schedule"
WEDNESDAY = date(2026, 12, 2)


@pytest.fixture
def at(monkeypatch):
    """Sets the clock to a time on Wednesday 2 Dec 2026, in Nairobi."""

    def set_clock(clock):
        moment = datetime.fromisoformat(f"2026-12-02T{clock}:00+03:00")
        monkeypatch.setattr(fleet_routes, "now", lambda: moment)

    set_clock("06:30")  # the senior pickup is on
    return set_clock


@pytest.fixture
def admin(client, accounts, trip_times, at):
    """The sample admin, with the sample buses, drivers, routes and week."""
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_week(WEDNESDAY)
    return bearer(log_in(client, "admin@example.com"))


def driver_id(email):
    return str(db.session.scalar(db.select(User.id).where(User.email == email)))


def rows_of(day, trip_id):
    return db.session.scalars(
        db.select(Shift).where(Shift.date == day, Shift.trip_id == trip_id).order_by(Shift.bus_id)
    ).all()


def sample_rows(day="2026-12-03", trip_id="trip-senior-pickup"):
    """The seeded rows of a shift, as the screen sends them back."""
    return [
        {"busId": r.bus_id, "driverId": str(r.driver_id) if r.driver_id else None,
         "routeId": r.route_id}
        for r in rows_of(date.fromisoformat(day), trip_id)
    ]  # fmt: skip


# ── Who may call ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", SCHEDULE), ("put", f"{SCHEDULE}/2026-12-03/trip-senior-pickup"),
     ("post", f"{SCHEDULE}/2026-12-03/trip-senior-pickup/copy")],
)  # fmt: skip
def test_only_admins_plan_the_schedule(client, accounts, method, path):
    assert getattr(client, method)(path).status_code == 401
    driver = bearer(log_in(client, "driver@example.com"))
    assert getattr(client, method)(path, headers=driver).status_code == 403


# ── GET /admin/schedule ───────────────────────────────────────────────────


def test_the_week_has_a_row_for_every_bus_in_every_shift(client, admin):
    response = client.get(SCHEDULE, headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/schedule")
    data = response.get_json()

    assert data["week"] == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert data["today"] == "2026-12-02"
    assert data["current"]["trip"]["id"] == "trip-senior-pickup"
    assert len(data["current"]["rows"]) == 8
    # 5 days × 4 trip times × 8 buses.
    assert len(data["shifts"]) == 160
    assert data["students"] == []
    assert len(data["drivers"]) == 8 and len(data["routes"]) == 7


def test_finished_shifts_are_marked_past(client, admin):
    past = client.get(SCHEDULE, headers=admin).get_json()["past"]
    assert past["2026-12-01-trip-senior-dropoff"] is True  # yesterday
    assert past["2026-12-02-trip-senior-pickup"] is False  # on now
    assert past["2026-12-02-trip-junior-pickup"] is False  # later today
    assert past["2026-12-03-trip-senior-pickup"] is False  # tomorrow


def test_another_week_and_its_empty_rows(client, admin):
    data = client.get(f"{SCHEDULE}?weekOf=2026-12-09", headers=admin).get_json()
    assert data["week"][0] == "2026-12-07"
    assert len(data["shifts"]) == 160
    assert {(r["driverId"], r["routeId"]) for r in data["shifts"]} == {(None, None)}
    assert data["shifts"][0]["id"] == "2026-12-07-trip-senior-pickup-bus-01"


# ── PUT /admin/schedule/{date}/{tripId} ───────────────────────────────────


def test_saves_a_shift_by_replacing_its_rows(client, admin):
    rows = sample_rows()
    joseph = driver_id("joseph.mwangi@example.com")
    # Bus 08 takes the Kilimani route with Joseph; Bus 03 is kept spare.
    for row in rows:
        if row["busId"] == "bus-08":
            row.update(driverId=joseph, routeId="route-kilimani")
        if row["busId"] == "bus-03":
            row.update(driverId=None, routeId=None)
    response = client.put(f"{SCHEDULE}/2026-12-03/trip-senior-pickup", json={"rows": rows},
                          headers=admin)  # fmt: skip
    assert response.status_code == 204

    saved = {r.bus_id: r for r in rows_of(date(2026, 12, 3), "trip-senior-pickup")}
    assert str(saved["bus-08"].driver_id) == joseph
    assert saved["bus-08"].route_id == "route-kilimani"
    assert saved["bus-03"].route_id is None
    # Other shifts are untouched.
    assert rows_of(date(2026, 12, 3), "trip-junior-pickup")[2].route_id == "route-kilimani"


def test_the_shift_running_now_can_still_change(client, admin):
    """A driver can fall ill while the bus is out."""
    url = f"{SCHEDULE}/2026-12-02/trip-senior-pickup"
    response = client.put(url, json={"rows": sample_rows("2026-12-02")}, headers=admin)
    assert response.status_code == 204


def test_a_finished_shift_cant_change(client, admin, at):
    at("08:05")  # the junior pickup is on: the senior pickup has finished
    url = f"{SCHEDULE}/2026-12-02/trip-senior-pickup"
    response = client.put(url, json={"rows": []}, headers=admin)
    assert response.status_code == 409
    assert_matches_contract(response, "/admin/schedule/{date}/{tripId}", "put")
    assert response.get_json()["error"] == {
        "code": "SHIFT_FINISHED",
        "message": "That shift has finished, so it can no longer be changed.",
        "fields": None,
    }
    assert len(rows_of(WEDNESDAY, "trip-senior-pickup")) == 8  # unchanged


def test_one_driver_cant_drive_two_buses_in_a_shift(client, admin):
    rows = sample_rows()
    peter = driver_id("driver@example.com")
    for row in rows:
        if row["busId"] == "bus-08":
            row.update(driverId=peter, routeId="route-kilimani")
    response = client.put(f"{SCHEDULE}/2026-12-03/trip-senior-pickup", json={"rows": rows},
                          headers=admin)  # fmt: skip
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "SHIFT_INVALID"
    assert response.get_json()["error"]["message"] == "Peter Otieno is already on Bus 03."


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"busId": "bus-99"}, "Unknown bus."),
        ({"busId": "bus-01", "driverId": "not-an-id"}, "Unknown driver."),
        ({"busId": "bus-01", "routeId": "route-nope"}, "Unknown route."),
    ],
)
def test_unknown_buses_drivers_and_routes(client, admin, row, message):
    url = f"{SCHEDULE}/2026-12-03/trip-senior-pickup"
    response = client.put(url, json={"rows": [row]}, headers=admin)
    assert response.status_code == 404
    assert response.get_json()["error"]["message"] == message


def test_a_parent_isnt_a_driver(client, admin):
    parent = driver_id("parent@example.com")
    url = f"{SCHEDULE}/2026-12-03/trip-senior-pickup"
    response = client.put(url, json={"rows": [{"busId": "bus-01", "driverId": parent}]},
                          headers=admin)  # fmt: skip
    assert response.get_json()["error"]["message"] == "Unknown driver."


def test_an_unknown_trip_time(client, admin):
    response = client.put(f"{SCHEDULE}/2026-12-03/trip-nope", json={"rows": []}, headers=admin)
    assert response.status_code == 404
    assert response.get_json()["error"]["message"] == "We could not find that trip time."


# ── POST /admin/schedule/{date}/{tripId}/copy ─────────────────────────────


def test_copies_a_shift_to_the_later_days_of_its_week(client, admin):
    # Monday's senior pickup: Bus 08 on Karen, Bus 07 spare.
    rows = sample_rows("2026-11-30")
    for row in rows:
        if row["busId"] == "bus-07":
            row.update(driverId=None, routeId=None)
    db.session.execute(db.delete(Shift).where(Shift.date == date(2026, 11, 30)))
    for row in rows:
        db.session.add(Shift(date=date(2026, 11, 30), trip_id="trip-senior-pickup",
                             bus_id=row["busId"], route_id=row["routeId"]))  # fmt: skip
    db.session.commit()

    response = client.post(f"{SCHEDULE}/2026-11-30/trip-senior-pickup/copy", headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/schedule/{date}/{tripId}/copy", "post")
    # Tuesday has finished; Wednesday's senior pickup is on now, so it still counts.
    assert response.get_json() == ["2026-12-02", "2026-12-03", "2026-12-04"]
    thursday = {r.bus_id: r for r in rows_of(date(2026, 12, 3), "trip-senior-pickup")}
    assert thursday["bus-07"].route_id is None
    # Tuesday kept its own rows.
    tuesday = {r.bus_id: r for r in rows_of(date(2026, 12, 1), "trip-senior-pickup")}
    assert tuesday["bus-07"].route_id == "route-karen"


# ── The shift on now, in the other screens ────────────────────────────────


def test_drivers_and_buses_show_who_is_out_now(client, admin):
    fleet = client.get("/api/v1/admin/fleet", headers=admin).get_json()
    bus_03 = next(b for b in fleet["buses"] if b["id"] == "bus-03")
    assert bus_03["now"]["driver"]["name"] == "Peter Otieno"
    assert bus_03["now"]["route"] == {"id": "route-kilimani", "name": "Kilimani route"}
    bus_08 = next(b for b in fleet["buses"] if b["id"] == "bus-08")
    assert bus_08["now"] == {"driver": None, "route": None}

    peter = next(d for d in fleet["drivers"] if d["name"] == "Peter Otieno")
    assert peter["now"]["bus"]["number"] == "Bus 03"
    joseph = next(d for d in fleet["drivers"] if d["name"] == "Joseph Mwangi")
    assert joseph["now"] is None


def test_routes_show_their_buses_and_only_bus_08_is_free(client, admin):
    response = client.get("/api/v1/admin/routes", headers=admin)
    assert_matches_contract(response, "/admin/routes")
    data = response.get_json()
    assert [b["number"] for b in data["freeBuses"]] == ["Bus 08"]
    kilimani = next(r for r in data["routes"] if r["name"] == "Kilimani route")
    assert [b["bus"]["number"] for b in kilimani["buses"]] == ["Bus 03"]
    assert kilimani["buses"][0]["driver"]["name"] == "Peter Otieno"
    assert kilimani["seats"] == 40
    assert kilimani["fit"]["status"] == "ok"
