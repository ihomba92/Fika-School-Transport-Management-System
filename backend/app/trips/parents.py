"""What a parent sees of a trip (Module 6, Part 3), and where a child is
on the student's page. Pure, tested in tests/test_parent_trip_rules.py.
`summarize` is lib/trip-summary.js's summarizeTrip, with the drop-off
phases added on 10 Dec 2026."""

import math
from datetime import datetime


def _at(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def minutes_until(target, now):
    """Whole minutes until `target`, rounded up, never below 0."""
    return max(0, math.ceil((_at(target) - now).total_seconds() / 60))


def pick_trip(candidates):
    """The family's trip to show: the one on the way, else the next one
    today, else the last one today. Each candidate has "status"
    (not-started | on-the-way | finished) and "startsAt"."""
    if not candidates:
        return None
    running = [c for c in candidates if c["status"] == "on-the-way"]
    if running:
        return min(running, key=lambda c: _at(c["startsAt"]))
    upcoming = [c for c in candidates if c["status"] == "not-started"]
    if upcoming:
        return min(upcoming, key=lambda c: _at(c["startsAt"]))
    return max(candidates, key=lambda c: _at(c["startsAt"]))


def progress_of(live_status, stops_passed, stop_count, position):
    """The contract's ParentTrip.progress from the office's LiveBus."""
    if live_status == "not-started":
        return {"status": "not-started", "position": position, "lastPassedIndex": -1}
    if live_status == "arrived":
        return {"status": "finished", "position": position, "lastPassedIndex": stop_count}
    return {"status": "on-the-way", "position": position, "lastPassedIndex": stops_passed}


def summarize(kind, stops, progress, your_stop_id, now):
    """What a parent wants to know, in one object (TripStatus.summary)."""
    your_index = next((i for i, s in enumerate(stops) if s["id"] == your_stop_id), -1)
    your_stop = stops[your_index] if your_index >= 0 else None
    school = stops[-1] if kind == "morning" else stops[0]
    found = {"yourStop": your_stop, "school": school, "firstStop": stops[0]}
    passed = progress["lastPassedIndex"]

    if progress["status"] == "not-started":
        return {**found, "phase": "not-started"}
    if kind == "evening":
        if progress["status"] == "finished" or passed >= your_index:
            return {**found, "phase": "home"}
        return {
            **found,
            "phase": "going-home",
            "minutesAway": minutes_until(your_stop["arrivesAt"], now),
            "stopsAway": your_index - passed,
            "lastPassed": stops[passed],
            "nextStop": stops[passed + 1],
        }
    if progress["status"] == "finished":
        return {**found, "phase": "at-school"}
    if passed < your_index:
        return {
            **found,
            "phase": "coming",
            "minutesAway": minutes_until(your_stop["arrivesAt"], now),
            "stopsAway": your_index - passed,
            "lastPassed": stops[passed],
            "nextStop": stops[passed + 1],
        }
    return {**found, "phase": "to-school", "minutesAway": minutes_until(school["arrivesAt"], now)}


CARRYING = ("coming", "to-school", "going-home")


def ride_kind(run, live_status, mark):
    """Where a child is on their trip on now (StudentToday.ride.kind), from
    the bus's status and the child's own mark at their stop."""
    if live_status == "not-started":
        return "not-started"
    if run == "morning":
        if mark != "picked-up":
            return "waiting"
        return "at-school" if live_status == "arrived" else "on-bus"
    return "dropped-off" if mark == "dropped-off" else "on-bus"
