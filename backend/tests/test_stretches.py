"""Stretches (decided 7 Dec 2026): a busy route is split into stretches of
stops on the Routes page, and the Schedule gives each stretch its own bus."""

from datetime import datetime

import pytest
from marshmallow import ValidationError
from test_routes import ROUTES, stop
from test_schedule import SCHEDULE, WEDNESDAY, rows_of, sample_rows

from app.cli import seed_sample_fleet, seed_sample_routes, seed_sample_week
from app.extensions import db
from app.fleet import routes as fleet_routes
from app.fleet.schemas import RouteSchema
from app.models import Shift, Stop
from conftest import bearer, log_in


@pytest.fixture
def office(client, accounts, trip_times, monkeypatch):
    """The sample fleet, routes and week, at 06:30 on Wednesday 2 Dec 2026."""
    moment = datetime.fromisoformat("2026-12-02T06:30:00+03:00")
    monkeypatch.setattr(fleet_routes, "now", lambda: moment)
    seed_sample_fleet()
    seed_sample_routes()
    seed_sample_week(WEDNESDAY)
    return bearer(log_in(client, "admin@example.com"))


# ── The route form ────────────────────────────────────────────────────────


def route(*stretches):
    stops = [
        {**stop(f"Stop {i}", f"06:{10 + i:02d}"), "stretch": n} for i, n in enumerate(stretches)
    ]
    return {"name": "Kileleshwa route", "stops": stops, "schoolTime": "07:10"}


@pytest.mark.parametrize("stretches", [(1, 1, 1), (1, 1, 2, 2), (1, 2, 3)])
def test_stretches_run_along_the_route(stretches):
    loaded = RouteSchema().load(route(*stretches))
    assert [s["stretch"] for s in loaded["stops"]] == list(stretches)


@pytest.mark.parametrize(
    ("stretches", "where", "message"),
    [
        ((2, 2), 0, "Stretches run along the route: keep this on stretch 1 or the next one"),
        ((1, 3), 1, "Stretches run along the route: keep this on stretch 1 or the next one"),
        ((1, 2, 1), 2, "Stretches run along the route: keep this on stretch 2 or the next one"),
    ],
)
def test_stretches_never_go_back_or_skip_one(stretches, where, message):
    with pytest.raises(ValidationError) as refused:
        RouteSchema().load(route(*stretches))
    assert refused.value.messages["stops"][where]["stretch"] == [message]


def test_splitting_a_route_saves_each_stops_stretch(client, office):
    kilimani = client.get(f"{ROUTES}/route-kilimani", headers=office).get_json()
    stops = kilimani["stops"][:-1]  # the school isn't sent
    half = len(stops) // 2
    sent = {
        "name": kilimani["name"],
        "schoolTime": kilimani["stops"][-1]["time"],
        "stops": [
            {
                **stop(s["name"], s["time"], s["position"], id=s["id"]),
                "stretch": 1 if i < half else 2,
            }
            for i, s in enumerate(stops)
        ],
    }
    response = client.put(f"{ROUTES}/route-kilimani", json=sent, headers=office)
    assert response.status_code == 200, response.get_json()
    saved = db.session.scalars(
        db.select(Stop.stretch).where(Stop.route_id == "route-kilimani").order_by(Stop.position)
    ).all()
    assert saved == [1] * half + [2] * (len(stops) - half)
    # Sent again without stretches (an older screen): each stop keeps its own.
    sent["stops"] = [{k: v for k, v in s.items() if k != "stretch"} for s in sent["stops"]]
    client.put(f"{ROUTES}/route-kilimani", json=sent, headers=office)
    db.session.expire_all()
    assert (
        db.session.scalars(
            db.select(Stop.stretch).where(Stop.route_id == "route-kilimani").order_by(Stop.position)
        ).all()
        == saved
    )


# ── The Schedule ──────────────────────────────────────────────────────────

DAY = "2026-12-03"
SHIFT = f"{SCHEDULE}/{DAY}/trip-senior-pickup"


def split_kilimani():
    stops = db.session.scalars(
        db.select(Stop).where(Stop.route_id == "route-kilimani").order_by(Stop.position)
    ).all()
    for stop_row in stops[len(stops) // 2 :]:
        stop_row.stretch = 2
    db.session.commit()


def test_each_stretch_gets_its_own_bus(client, office):
    split_kilimani()
    rows = sample_rows()
    spare = next(r for r in rows if r["routeId"] is None)  # Bus 08
    spare.update(routeId="route-kilimani", stretch=2)
    response = client.put(SHIFT, json={"rows": rows}, headers=office)
    assert response.status_code == 204, response.get_json()
    thursday = WEDNESDAY.replace(day=3)
    saved = {r.bus_id: (r.route_id, r.stretch) for r in rows_of(thursday, "trip-senior-pickup")}
    assert saved[spare["busId"]] == ("route-kilimani", 2)
    assert saved["bus-03"] == ("route-kilimani", 1)

    week = client.get(SCHEDULE, query_string={"date": DAY}, headers=office).get_json()
    row = next(r for r in week["shifts"] if r["busId"] == spare["busId"] and r["date"] == DAY
               and r["tripId"] == "trip-senior-pickup")  # fmt: skip
    assert row["stretch"] == 2


def test_two_buses_on_one_stretch_are_refused(client, office):
    rows = sample_rows()
    spare = next(r for r in rows if r["routeId"] is None)
    spare["routeId"] = "route-kilimani"  # stretch 1, which Bus 03 already runs
    response = client.put(SHIFT, json={"rows": rows}, headers=office)
    assert response.status_code == 409
    assert response.get_json()["error"]["message"] == "Kilimani route already has Bus 03."


def test_a_stretch_the_route_doesnt_have_is_refused(client, office):
    rows = sample_rows()
    next(r for r in rows if r["busId"] == "bus-03")["stretch"] = 2
    response = client.put(SHIFT, json={"rows": rows}, headers=office)
    assert response.status_code == 409
    assert response.get_json()["error"]["message"] == "Kilimani route has 1 stretch."


def test_copying_a_shift_keeps_its_stretches(client, office):
    split_kilimani()
    rows = sample_rows()
    spare = next(r for r in rows if r["routeId"] is None)
    spare.update(routeId="route-kilimani", stretch=2)
    client.put(SHIFT, json={"rows": rows}, headers=office)
    response = client.post(f"{SHIFT}/copy", headers=office)
    assert response.status_code == 200
    friday = db.session.scalar(
        db.select(Shift).where(
            Shift.date == WEDNESDAY.replace(day=4),
            Shift.trip_id == "trip-senior-pickup",
            Shift.bus_id == spare["busId"],
        )
    )
    assert (friday.route_id, friday.stretch) == ("route-kilimani", 2)
