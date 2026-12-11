"""How a running bus is doing, for the office's live map (Module 6, Part 2,
decided 10 Dec 2026). Pure, so the cases are tested without a database
(tests/test_live_rules.py). The status words are lib/bus-status.js's.

A stop is passed when the driver marks its last child. The delay is how much
later than its map time on the trip time the last passed stop was passed;
before any stop, how late the trip started, or, not started, how far past
the trip time it is. Every later stop is expected that much later."""

from datetime import datetime, timedelta

from app.trips.rules import iso

LATE_AFTER_MINUTES = 5
SIGNAL_LOST_AFTER = timedelta(minutes=2)
# Positions the server keeps (decided 10 Dec 2026).
KEEP_EVERY = timedelta(seconds=5)
AHEAD_LIMIT = timedelta(minutes=2)
BEHIND_LIMIT = timedelta(minutes=10)
UPCOMING = 4


def keep_position(recorded_at, last_kept_at, now):
    """Whether to store a position: within 2 minutes ahead and 10 behind the
    server's clock, and at least 5 seconds after the last one kept."""
    if recorded_at > now + AHEAD_LIMIT or recorded_at < now - BEHIND_LIMIT:
        return False
    return last_kept_at is None or recorded_at - last_kept_at >= KEEP_EVERY


def _at(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _minutes_late(actual, planned):
    seconds = (_at(actual) - _at(planned)).total_seconds()
    return max(0, int(seconds // 60))


def last_passed_index(run):
    """The index of the last stop passed: the one before the next stop
    (trip_run heads for the last stop once everyone is marked)."""
    return max(0, run["nextStopIndex"] - 1)


def pass_time(stop):
    """When a stop was passed: its last child's mark, or None for a stop
    with nobody marked there (the school on a drop-off)."""
    times = [r["mark"]["at"] for r in stop["riders"] if r.get("mark") and r["mark"].get("at")]
    return max(times, key=_at) if times else None


def delay_minutes(planned, run, started_at, now):
    """How far behind its map times the bus is, never below 0.

    planned  the trip's stops timed on the trip time (rules.timed_stops
             without a start), as `arrivesAt`
    run      rules.trip_run's answer, its marks carrying `at`
    """
    if not planned:
        return 0
    if started_at is None:
        return _minutes_late(now, planned[0]["arrivesAt"])
    index = last_passed_index(run)
    for i in range(index, -1, -1):
        passed = pass_time(run["stops"][i]) if i < len(run["stops"]) else None
        if passed is not None:
            return _minutes_late(passed, planned[i]["arrivesAt"])
    return _minutes_late(started_at, planned[0]["arrivesAt"])


def bus_status(started_at, ended_at, last_seen_at, delay, now):
    """`not-started`, `arrived`, `signal-lost` (running with no position for
    2 minutes, counted from the start until the first), `late` from 5
    minutes behind, else `on-time`."""
    if started_at is None:
        return "not-started"
    if ended_at is not None:
        return "arrived"
    if now - (last_seen_at or started_at) > SIGNAL_LOST_AFTER:
        return "signal-lost"
    return "late" if delay >= LATE_AFTER_MINUTES else "on-time"


def delayed(stops, minutes):
    """The stops expected `minutes` later than planned."""
    moved = timedelta(minutes=minutes)
    return [{**stop, "arrivesAt": iso(_at(stop["arrivesAt"]) + moved)} for stop in stops]


def upcoming(stops, run):
    """The next four stops from the next one, each with the names of the
    children getting on (pickup) or off (drop-off) there.

    stops  the delayed stops, in trip_run's order
    """
    start = run["nextStopIndex"]
    return [
        {**stop, "riders": [r["name"] for r in run["stops"][i]["riders"]]}
        for i, stop in enumerate(stops[start : start + UPCOMING], start)
    ]
