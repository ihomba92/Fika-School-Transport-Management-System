"""A driver's trip, worked out from what is stored (Module 6, Part 1). Pure,
so the cases are tested without a database (tests/test_trip_rules.py), and
`trip_run` is `lib/trip-run.js` line for line, so the screen and the server
can't disagree.

A trip is one shift row: a bus with a route on one trip time and one stretch
(decided 10 Dec 2026). Its stops are those a child of that trip time and
stretch uses, then the school; its times come from the map, forward from the
trip time until it starts, then forward from when the driver pressed Start.
"""

from datetime import datetime, timedelta

from app.fleet.riders import run_stops_used, trip_riders
from app.fleet.route_rules import run_stops
from app.fleet.trip_times import NAIROBI, to_minutes

DONE = {"morning": "picked-up", "evening": "dropped-off"}
STOP_KEY = {"morning": "morningStopId", "evening": "eveningStopId"}
ABSENT_THIS_MORNING = "Absent this morning"
DIDNT_BOARD = "Didn’t board at school"


# ── Stops and times ───────────────────────────────────────────────────────


def iso(moment):
    """An aware datetime as the contract writes it, in Nairobi time."""
    return moment.astimezone(NAIROBI).isoformat() if moment is not None else None


def at_nairobi(day, clock):
    """`day` at "HH:MM" in Nairobi, as an aware datetime."""
    hour, minute = map(int, clock.split(":"))
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=NAIROBI)


def trip_stops(route, trip, riders, stretch):
    """The stops a trip calls at, in its order, each with its map time on
    this trip time: pickups end at the school, drop-offs start there."""
    stops = run_stops(route, trip)
    return run_stops_used(stops, riders, route["id"], trip, stretch)


def timed_stops(stops, day, started_at=None):
    """Each stop with `arrivesAt`: the map times on the trip time, or, once
    started, the same gaps forward from `started_at`."""
    if not stops:
        return []
    first = at_nairobi(day, stops[0]["time"])
    moved = (started_at - first) if started_at else timedelta(0)
    return [{**stop, "arrivesAt": iso(at_nairobi(day, stop["time"]) + moved)} for stop in stops]


# ── Who rides, and why someone isn't expected ─────────────────────────────


def trip_students(riders, route_id, trip, stretch):
    """The riders on this trip: their grade's trip time, this route, this
    stretch (app/fleet/riders.py's riders)."""
    return [
        rider
        for rider, seat in trip_riders(riders, trip)
        if seat["routeId"] == route_id and seat["stretch"] == stretch
    ]


def absent_reason(absence, trip_key):
    """Why a child isn't expected on a drop-off, or None.

    absence  {"at": "pickup" | "boarding", "tripKey", "cleared": bool} or None
    A child marked missing at this trip's own boarding check shows as missing
    there, not as a reason; one the office cleared is expected again."""
    if absence is None or absence["cleared"]:
        return None
    if absence["at"] == "boarding" and absence["tripKey"] == trip_key:
        return None
    return ABSENT_THIS_MORNING if absence["at"] == "pickup" else DIDNT_BOARD


def boarding_check(riders, reasons, marks):
    """The check at school before a drop-off leaves (the contract's
    BoardingCheck).

    riders   the contract's Rider dicts on this trip
    reasons  {rider id: absent_reason(...)}
    marks    {rider id: {"mark": "boarded" | "missing", "at"}}
    """
    rows = []
    for rider in riders:
        reason = reasons.get(rider["id"])
        rows.append(
            {
                "id": rider["id"],
                "name": rider["name"],
                "grade": rider["grade"],
                "photoUrl": rider["photoUrl"],
                "guardian": rider["guardian"],
                "absentReason": reason,
                "mark": None if reason else marks.get(rider["id"]),
            }
        )
    expected = [r for r in rows if not r["absentReason"]]

    def count(mark):
        return sum(1 for r in expected if r["mark"] and r["mark"]["mark"] == mark)

    return {
        "riders": rows,
        "expected": len(expected),
        "boarded": count("boarded"),
        "missing": count("missing"),
        "absent": len(rows) - len(expected),
        "isComplete": all(r["mark"] for r in expected),
    }


def dropoff_marks(riders, reasons, boarding, marks):
    """On a drop-off, a child absent for the day or missing at boarding is
    marked absent already, and the driver can't change it."""
    found = dict(marks)
    for rider in riders:
        missing = (boarding.get(rider["id"]) or {}).get("mark") == "missing"
        reason = reasons.get(rider["id"]) or (DIDNT_BOARD if missing else None)
        if reason:
            found[rider["id"]] = {"mark": "absent", "isLocked": True, "reason": reason}
    return found


# ── lib/trip-run.js ───────────────────────────────────────────────────────


def trip_run(kind, stops, riders, marks):
    """The driver's view of a trip in progress: each stop's riders and their
    marks, the next stop, and the counts. `marks` maps rider id → RiderMark."""
    key = STOP_KEY[kind]
    on_this_run = [r for r in riders if r.get(key)]

    run_stops_ = []
    for stop in stops:
        here = [{**r, "mark": marks.get(r["id"])} for r in on_this_run if r[key] == stop["id"]]
        run_stops_.append(
            {
                **stop,
                "riders": here,
                "hasRiders": bool(here),
                "isDone": bool(here) and all(r["mark"] for r in here),
            }
        )

    # The next stop is the first with students still to mark; when everyone
    # is marked, the last stop (the school, or the last drop-off).
    next_index = next(
        (i for i, s in enumerate(run_stops_) if s["hasRiders"] and not s["isDone"]),
        len(run_stops_) - 1,
    )
    all_marks = [(marks.get(r["id"]) or {}).get("mark") for r in on_this_run]
    absent = all_marks.count("absent")
    done = all_marks.count(DONE[kind])
    # Morning: on board = picked up so far. Evening: everyone who rode (not
    # absent) minus those already dropped off.
    on_board = done if kind == "morning" else len(on_this_run) - absent - done
    last = len(run_stops_) - 1
    return {
        "stops": run_stops_,
        "nextStopIndex": next_index,
        "nextStop": run_stops_[next_index] if run_stops_ else None,
        "riderCount": len(on_this_run),
        "onBoard": on_board,
        "markedCount": done + absent,
        "stopsLeft": sum(
            1 for i, s in enumerate(run_stops_) if i >= next_index and (s["hasRiders"] or i == last)
        ),
        "isEveryoneMarked": all(all_marks),
    }


def trip_status(started_at, ended_at):
    if ended_at is not None:
        return "ended"
    return "active" if started_at is not None else "ready"


def ends_at(stops):
    """The expected arrival at the last stop: the school on a pickup, the
    last drop-off on a drop-off."""
    return stops[-1]["arrivesAt"] if stops else None


def first_minutes(stops):
    """When the first stop is due, in minutes since midnight (sorting trips)."""
    return to_minutes(stops[0]["time"]) if stops else 0
