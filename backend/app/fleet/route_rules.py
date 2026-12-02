"""Route rules, ported from the front end: `runStops` (src/lib/shifts.js) and
`routeFit` with `freeBusSuggestion` (src/lib/route-fit.js). Tested with the
same cases in tests/test_route_rules.py.

Routes, stops and buses are the contract's dicts (`Route.to_dict()`,
`Bus.to_dict()`), so both sides can be tested alike.
"""

from app.fleet.trip_times import to_clock, to_minutes

# ── Stop times on each trip time ──────────────────────────────────────────


def run_stops(route, trip):
    """A route's stops with their times on `trip` (FR-3.10, FR-3.11).

    Stops are saved with the times of one pickup. A pickup at another time
    keeps the gaps and starts at the trip's time; a drop-off runs the stops
    in reverse from the school, leaving at the trip's time.
    """
    stops = route["stops"]
    start = to_minutes(trip["time"])
    if trip["run"] == "morning":
        shift = start - to_minutes(stops[0]["time"])
        return [{**stop, "time": to_clock(to_minutes(stop["time"]) + shift)} for stop in stops]
    school = to_minutes(stops[-1]["time"])
    return [
        {**stop, "time": to_clock(start + school - to_minutes(stop["time"]))}
        for stop in reversed(stops)
    ]


def times_trip(trips, trip):
    """The pickup whose times the Routes screen shows: this shift's trip if
    it is a pickup, else the day's first pickup (else the trip itself)."""
    if trip is None or trip["run"] == "morning":
        return trip
    return next((t for t in trips if t["run"] == "morning"), trip)


# ── How a route's students fit its buses ──────────────────────────────────

# Over 90% full the route has no room for new students; under half full a
# smaller bus would do and the bigger one could serve a growing route.
FULL_SHARE = 0.9
ROOMY_SHARE = 0.5


def seats_needed(load):
    """A route needs as many seats as its busiest trip. `load` is {trip: students}."""
    return max([0, *load.values()])


def route_fit(load, seats):
    """How well a route's students fit the seats of the buses on it.

    status  'no-bus' | 'over' | 'full' | 'ok' | 'roomy'
    share   seats used, 0–1 (None with no bus)
    """
    used = seats_needed(load)
    if seats is None:
        return {"status": "no-bus", "used": used, "share": None}
    share = used / seats
    if used > seats:
        status = "over"
    elif share >= FULL_SHARE:
        status = "full"
    elif used > 0 and share < ROOMY_SHARE:
        status = "roomy"
    else:
        status = "ok"
    return {"status": status, "used": used, "share": share}


def free_bus_suggestion(fit, seats, bus_count, free_buses):
    """A bus on no route this shift that would help, or None. The smallest
    one that does, keeping big buses free. Only a suggestion: the admin
    changes the schedule.

    no bus      → 'assign': a free bus with a seat for every student
    over, full  → 'add': a second bus that covers the students without a seat
    roomy       → 'smaller': with one bus, a smaller one that still fits
    """
    smallest_first = sorted(free_buses, key=lambda bus: bus["seats"])

    def pick(kind, test):
        bus = next((b for b in smallest_first if test(b)), None)
        return {"kind": kind, "bus": bus} if bus else None

    if fit["status"] == "no-bus":
        return pick("assign", lambda bus: bus["seats"] >= fit["used"])
    if fit["status"] in ("over", "full"):
        shortfall = max(1, fit["used"] - seats)
        return pick("add", lambda bus: bus["seats"] >= shortfall)
    if fit["status"] == "roomy" and bus_count == 1:
        return pick("smaller", lambda bus: fit["used"] <= bus["seats"] < seats)
    return None
