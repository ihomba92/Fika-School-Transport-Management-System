"""The road between stops and the times it gives (Module 5, Part 1). The
tests never call a real router."""

import pytest
import requests

from app import routing
from app.routing import ask_router, estimated_legs, read_answer, road_key, thin, time_forward

LNG = 36.78
POINTS = [[-1.30, LNG], [-1.29, LNG], [-1.28, LNG]]  # two legs of about 1.1 km


def osrm(durations, coordinates=None, code="Ok"):
    """An OSRM /route answer: [lng, lat] points and one leg per duration."""
    coordinates = coordinates or [[LNG, -1.30], [LNG + 0.001, -1.295], [LNG, -1.28]]
    return {
        "code": code,
        "routes": [
            {
                "geometry": {"coordinates": coordinates},
                "legs": [{"duration": d} for d in durations],
            }
        ],
    }


# ── The fingerprint ───────────────────────────────────────────────────────


def test_the_same_stops_give_the_same_key():
    assert road_key(POINTS) == road_key([list(p) for p in POINTS])
    assert len(road_key(POINTS)) == 64


def test_any_change_gives_a_new_key():
    moved = [POINTS[0], [-1.2901, LNG], POINTS[2]]
    assert road_key(moved) != road_key(POINTS)
    assert road_key(list(reversed(POINTS))) != road_key(POINTS)


# ── The router's answer ───────────────────────────────────────────────────


def test_an_answer_becomes_a_line_and_leg_minutes():
    line, legs = read_answer(osrm([270, 420]), legs=2)
    assert line[0] == [-1.30, LNG]  # turned round to [lat, lng]
    assert legs == [4.5, 7.0]


@pytest.mark.parametrize(
    "answer",
    [
        osrm([270], code="NoRoute"),
        osrm([270]),  # one leg for two
        {"code": "Ok", "routes": []},
        {"message": "Too many requests"},
        None,
    ],
)
def test_an_answer_that_isnt_a_route_is_none(answer):
    assert read_answer(answer, legs=2) is None


def test_a_long_line_is_thinned_but_keeps_its_ends():
    line = [[i, i] for i in range(2000)]
    thinned = thin(line, most=600)
    assert len(thinned) <= 600
    assert thinned[0] == [0, 0] and thinned[-1] == [1999, 1999]


def test_without_the_router_legs_are_estimated():
    # 1.1 km straight is 1.56 km of road at 20 km/h: 4.7 minutes.
    assert estimated_legs(POINTS) == [4.7, 4.7]


# ── Times ─────────────────────────────────────────────────────────────────


def stop(time="00:00", id="s"):
    return {"id": id, "time": time}


def test_the_bus_is_at_the_first_stop_when_it_starts():
    stops = [stop(id="a"), stop(id="b"), stop(id="c"), stop(id="school")]
    timed = time_forward(stops, legs=[4.5, 7.0, 20], start="06:00")
    # b: 06:00 + 1 + 4.5 → 06:06; c: + 1 + 7 → 13.5 → 06:14; school: + 1 + 20 → 34.5 → 06:35
    assert [s["time"] for s in timed] == ["06:00", "06:06", "06:14", "06:35"]


def test_minutes_add_up_before_rounding():
    stops = [stop() for _ in range(5)]
    timed = time_forward(stops, legs=[0.2, 0.2, 0.2, 0.2], start="06:00")
    # Four legs of 1.2 minutes are 4.8 minutes: 06:05, not four rounded-up 2s.
    assert timed[-1]["time"] == "06:05"


def test_the_times_sent_are_ignored():
    stops = [stop("09:00"), stop("05:00"), stop("12:00", "school")]
    timed = time_forward(stops, legs=[4.2, 9.6], start="06:30")
    # 1 + 4.2 → 06:36 (5.2 rounded up); + 1 + 9.6 → 15.8 → 06:46
    assert [s["time"] for s in timed] == ["06:30", "06:36", "06:46"]


# ── Asking the router ─────────────────────────────────────────────────────


class Answer:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return self.body


@pytest.fixture
def router(app, monkeypatch):
    sent = []

    def get(url, params, headers, timeout):
        sent.append((url, params, headers))
        return router.answer

    router.answer = Answer(osrm([270, 420]))
    router.sent = sent
    # Tests run with the router off (TestingConfig); this one stands in for it.
    app.config["ROUTER_URL"] = "https://router.project-osrm.org"
    monkeypatch.setattr(routing.requests, "get", get)
    monkeypatch.setattr(routing, "ONE_SECOND", 0)
    with app.app_context():
        yield router


def test_the_router_is_asked_by_name_with_lng_lat(router, app):
    assert ask_router(POINTS) is not None
    url, params, headers = router.sent[0]
    assert url == (
        "https://router.project-osrm.org/route/v1/driving/"
        "36.780000,-1.300000;36.780000,-1.290000;36.780000,-1.280000"
    )
    assert params == {"overview": "full", "geometries": "geojson"}
    assert headers["User-Agent"].startswith("Fika school transport")


def test_a_router_that_fails_gives_none(router):
    router.answer = Answer({}, status=503)
    assert ask_router(POINTS) is None


def test_no_router_url_means_no_request(router, app):
    app.config["ROUTER_URL"] = ""
    assert ask_router(POINTS) is None
    assert router.sent == []


# ── A route's road, kept up to date ───────────────────────────────────────


@pytest.fixture
def kilimani(router, accounts, trip_times):
    from app.cli import seed_sample_fleet, seed_sample_routes
    from app.extensions import db
    from app.models import Route

    seed_sample_fleet()
    seed_sample_routes()
    route = db.session.get(Route, "route-kilimani")
    legs = len(route.stops)  # one leg per stop: each to the next, the last to school
    router.answer = Answer(osrm([300] * legs))
    return route


def test_a_route_is_drawn_and_timed_from_the_road(kilimani, router):
    from app.routing import refresh_road

    start = kilimani.stops[0].arrives_at
    refresh_road(kilimani)
    assert kilimani.road_line and kilimani.leg_minutes == [5.0] * len(kilimani.stops)
    assert kilimani.stops[0].arrives_at == start  # the bus starts at the first stop
    # Each leg is 5 minutes and a minute standing: 6 minutes a stop.
    gaps = [
        (b.hour * 60 + b.minute) - (a.hour * 60 + a.minute)
        for a, b in zip(
            [s.arrives_at for s in kilimani.stops] + [kilimani.school_time],
            [s.arrives_at for s in kilimani.stops][1:] + [kilimani.school_time],
            strict=False,
        )
    ]
    assert set(gaps[:-1]) == {6}


def test_the_router_is_asked_again_only_when_the_stops_move(kilimani, router):
    from app.routing import refresh_road

    refresh_road(kilimani)
    refresh_road(kilimani)
    assert len(router.sent) == 1  # same stops: the kept road is used
    kilimani.stops[1].latitude += 0.001
    refresh_road(kilimani)
    assert len(router.sent) == 2


def test_without_the_router_the_route_is_timed_by_estimate(kilimani, router, app):
    from app.routing import refresh_road

    app.config["ROUTER_URL"] = ""
    refresh_road(kilimani)
    assert kilimani.road_line is None and kilimani.road_key is None
    assert kilimani.leg_minutes and all(m > 0 for m in kilimani.leg_minutes)
    assert "line" not in kilimani.to_dict()
