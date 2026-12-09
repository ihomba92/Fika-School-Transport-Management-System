"""The road a bus takes, and how long each leg of it lasts (Module 5,
decided 9 Dec 2026).

Fika asks an OSRM server (the open-source router on OpenStreetMap roads)
once when a route's stops change and keeps the answer with the route: the
line to draw and the driving minutes of each leg. When it can't be reached,
the line is drawn straight and each leg is estimated as before: straight
distance × 1.4 at 20 km/h (app/students/placement.py).

Stop times come from the map, never typed (decided 9 Dec 2026). The office
sets only when the bus starts, each trip time's start; the bus is at the
first stop then. Each later stop's time is the one before, plus the minute
the bus stands there and the drive along the road; the school's time, the
arrival, comes out at the end. Stops are stored with the times of one
pickup from the first stop; run_stops moves them to each trip time.
"""

import hashlib
import math
import threading
import time
from datetime import time as clock_time

import requests
from flask import current_app

from app.fleet.trip_times import to_clock, to_minutes
from app.geo import STOP_MINUTES, metres, road_minutes
from app.logs import log

_lock = threading.Lock()
_last_request = 0.0
ONE_SECOND = 1.0
TIMEOUT_SECONDS = 8
# A line with more points than this is thinned for the maps.
MAX_LINE_POINTS = 600


# ── Which stops the road was worked out for ───────────────────────────────


def road_key(points):
    """A fingerprint of the stops' positions, in order, school last. The
    same stops in the same order give the same key; any change, a new one."""
    text = ";".join(f"{lat:.5f},{lng:.5f}" for lat, lng in points)
    return hashlib.sha256(text.encode()).hexdigest()


# ── The router's answer ───────────────────────────────────────────────────


def thin(line, most=MAX_LINE_POINTS):
    """Every nth point so the line has at most `most`, keeping both ends."""
    if len(line) <= most:
        return line
    step = math.ceil((len(line) - 1) / (most - 1))
    return [*line[:-1:step], line[-1]]


def read_answer(answer, legs):
    """OSRM's /route answer → (line, leg minutes), or None if it isn't a
    route through every stop. OSRM writes [lng, lat]; Fika writes [lat, lng]."""
    try:
        route = answer["routes"][0]
        coordinates = route["geometry"]["coordinates"]
        durations = [leg["duration"] for leg in route["legs"]]
    except (KeyError, IndexError, TypeError):
        return None
    if answer.get("code") != "Ok" or len(durations) != legs or len(coordinates) < 2:
        return None
    line = thin([[round(lat, 5), round(lng, 5)] for lng, lat in coordinates])
    return line, [round(seconds / 60, 1) for seconds in durations]


def estimated_legs(points):
    """Each leg's minutes without the router: straight distance × 1.4 at 20 km/h."""
    return [round(road_minutes(metres(a, b)), 1) for a, b in zip(points, points[1:], strict=False)]


# ── Times ─────────────────────────────────────────────────────────────────


def time_forward(stops, legs, start):
    """The stops (dicts, school last) timed forward from `start` ("06:00")
    at the first stop: each next stop is the one before, plus a minute
    standing there and the leg's driving minutes. The minutes add up before
    rounding up, so many short legs don't each gain a whole minute.
    `legs[i]` is the drive from stop i to stop i + 1."""
    base = to_minutes(start)
    reach = 0.0
    times = [base]
    for leg in legs:
        reach += STOP_MINUTES + leg
        times.append(base + math.ceil(reach))
    return [{**stop, "time": to_clock(t)} for stop, t in zip(stops, times, strict=True)]


# ── Asking the router ─────────────────────────────────────────────────────


def ask_router(points):
    """The road through `points` ([lat, lng], first stop to school):
    (line, leg minutes), or None when the router is off, unreachable or
    gives no route. At most one request a second, naming the app."""
    global _last_request
    base = current_app.config.get("ROUTER_URL")
    if not base or len(points) < 2:
        return None
    coordinates = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in points)
    with _lock:
        wait = _last_request + ONE_SECOND - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        try:
            response = requests.get(
                f"{base.rstrip('/')}/route/v1/driving/{coordinates}",
                params={"overview": "full", "geometries": "geojson"},
                headers={"User-Agent": current_app.config["GEOCODER_USER_AGENT"]},
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            answer = response.json()
        except (requests.RequestException, ValueError) as error:
            log.warning("router.failed", error=type(error).__name__)
            return None
    found = read_answer(answer, len(points) - 1)
    if found is None:
        log.warning("router.no_route", stops=len(points))
    return found


# ── Keeping a route's road and times up to date ───────────────────────────

# The time stops are stored with when a route has none yet: the pickup from
# the first stop at 06:00. Each trip time moves them to its own start.
STORED_START = "06:00"


def refresh_road(route, ask=True):
    """After a route's stops change: the road and each leg's minutes (asked
    again only if the stops moved), then every stop's time and the arrival
    at school, forward from the first stop. Without the router the legs are
    estimated and the line stays straight. Writes the route's rows."""
    stops = route.to_dict()["stops"]
    points = [stop["position"] for stop in stops]
    key = road_key(points)
    if key != route.road_key or route.leg_minutes is None:
        found = ask_router(points) if ask else None
        if found is not None:
            route.road_line, route.leg_minutes = found
        else:
            route.road_line, route.leg_minutes = None, estimated_legs(points)
        # Remember the stops only when the router answered, so a route
        # timed by estimate asks again next time it changes.
        route.road_key = key if found is not None else None
    start = route.stops[0].arrives_at.strftime("%H:%M") if route.stops else STORED_START
    timed = time_forward(stops, route.leg_minutes, start)
    for row, values in zip(route.stops, timed, strict=False):
        row.arrives_at = _clock(values["time"])
    route.school_time = _clock(timed[-1]["time"])


def _clock(text):
    return clock_time.fromisoformat(text)
