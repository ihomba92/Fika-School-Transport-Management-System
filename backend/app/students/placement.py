"""Placing a child on a route (Module 2, Part 4, decided 6 Dec 2026): the
child's pin becomes a stop.

- Within 100 m of a stop on the route, the child shares it. Its time
  doesn't change.
- Otherwise a new stop goes where it adds the least distance to the route.
  Times run forward from the start (decided 9 Dec 2026): the stops after
  it, and the arrival at school, come later by the minutes the detour takes.
- A stop nobody uses any more is removed, and the stops after it come
  earlier again by the minutes it saved.

Distances are straight lines × 1.4 for roads, at 20 km/h through traffic,
plus 1 minute to stop. Good enough to order stops and move times by a few
minutes; a routing service can replace `road_minutes` later.

Works on the contract's dicts: a route's `stops` from `Route.to_dict()`,
in pickup order and ending at the school, each with `position` and `time`.
"""

import math

from app.fleet.trip_times import to_clock, to_minutes
from app.geo import STOP_MINUTES, metres, road_minutes  # noqa: F401  (used by callers too)

SHARE_METRES = 100
# A route whose nearest stop is further than this from the child's pin gets
# a warning on the card (decided 7 Dec 2026).
FAR_METRES = 1500


def shared_stop(stops, pin):
    """The nearest stop within 100 m of the pin, and its distance, or
    (None, None). The school is never shared: children are picked up at home."""
    nearest = min(
        ((metres(s["position"], pin), s) for s in stops if s["id"] != "school"),
        default=(None, None),
        key=lambda pair: pair[0],
    )
    distance, stop = nearest
    if stop is None or distance > SHARE_METRES:
        return None, None
    return stop, round(distance)


def cheapest_insertion(stops, pin):
    """Where a new stop adds the least distance: (index, added metres). The
    index is its place in pickup order, before the school; index 0 makes
    it the first stop, where the bus starts."""
    best = None
    for index in range(len(stops)):  # the school is last: never insert after it
        after = stops[index]["position"]
        if index == 0:
            added = metres(pin, after)
        else:
            before = stops[index - 1]["position"]
            added = metres(before, pin) + metres(pin, after) - metres(before, after)
        if best is None or added < best[1]:
            best = (index, added)
    return best[0], round(best[1])


def detour_minutes(added_metres):
    """Whole minutes the detour adds: driving plus the minute to stop."""
    return math.ceil(road_minutes(added_metres) + STOP_MINUTES)


def stretch_at(stops, index):
    """The stretch a new stop at `index` joins: the next stop's, or, just
    before the school, the last stop's. 1 on a route with no stops yet."""
    after = stops[index]
    if after["id"] != "school":
        return after.get("stretch", 1)
    return stops[index - 1].get("stretch", 1) if index > 0 else 1


def insert_stop(stops, pin, name, landmark=None):
    """The route's stops with a new one at the cheapest place: (stops, new
    stop), timed forward from the start (decided 9 Dec 2026). The new stop
    is the one before it, plus a minute standing there and the drive; every
    stop after it, and the school, come later by the detour. A new first
    stop is where the bus now starts, and everything after it moves later.
    It joins the stretch of the stops around it. This is the card's preview;
    on saving, app/routing.py times the whole route from the road."""
    index, added = cheapest_insertion(stops, pin)
    if index == 0:
        first = stops[0]
        when = to_minutes(first["time"])
        later = math.ceil(STOP_MINUTES + road_minutes(metres(pin, first["position"])))
    else:
        before = stops[index - 1]
        reach = math.ceil(STOP_MINUTES + road_minutes(metres(before["position"], pin)))
        when = to_minutes(before["time"]) + reach
        later = detour_minutes(added)
    new = {
        "id": None,  # the caller gives it one when saving
        "name": name,
        "position": list(pin),
        "time": to_clock(when),
        "stretch": stretch_at(stops, index),
    }
    if landmark:
        new["landmark"] = landmark
    moved = [
        {**s, "time": to_clock(to_minutes(s["time"]) + later)} if i >= index else s
        for i, s in enumerate(stops)
    ]
    return [*moved[:index], new, *moved[index:]], new


def remove_stop(stops, stop_id):
    """The route's stops without one nobody uses: the stops after it, and
    the school, come earlier by the minutes it took. Removing the first stop
    makes the next one the start."""
    index = next(i for i, s in enumerate(stops) if s["id"] == stop_id)
    if index == 0:
        saved = to_minutes(stops[1]["time"]) - to_minutes(stops[0]["time"])
    else:
        before = stops[index - 1]["position"]
        here = stops[index]["position"]
        after = stops[index + 1]["position"]
        saved = detour_minutes(metres(before, here) + metres(here, after) - metres(before, after))
    return [
        {**s, "time": to_clock(to_minutes(s["time"]) - saved)} if i > index else s
        for i, s in enumerate(stops)
        if i != index
    ]


def stop_name(address):
    """A new stop is named after the street in the parent's address, the
    part before the first comma: "Argwings Kodhek Rd, Kilimani" → "Argwings
    Kodhek Rd". The office can rename it on the Routes page."""
    street = (address or "").split(",")[0].strip()[:60].strip()
    return street if len(street) >= 2 else "New stop"


def nearest_metres(stops, pin):
    """How close a route passes to the pin: the distance to its nearest
    stop, or to the school for a route with no stops yet."""
    homes = [s for s in stops if s["id"] != "school"] or stops
    return round(min(metres(s["position"], pin) for s in homes))


def km(distance):
    """1500 → "1.5 km"; 900 → "900 m"."""
    return f"{distance / 1000:.1f} km" if distance >= 1000 else f"{distance} m"


def far_warning(route_name, distance, child_first_name, run):
    """The card's warning for a route far from the pin, or None."""
    if distance <= FAR_METRES:
        return None
    point = "pickup point" if run == "morning" else "drop-off point"
    return f"{route_name} is {km(distance)} from {child_first_name}'s {point}."


def trip_words(trip_name):
    """ "Junior pickup" → "junior pickup", for the middle of a sentence."""
    return trip_name[:1].lower() + trip_name[1:]


def seat_problem(route_name, bus, riders, trip_name):
    """Why the child can't join this route on this trip time, or None:
    no bus on their stretch, or no free seat on it (decided 7 Dec 2026).
    `bus` is the contract's Bus or None; `riders` the students it already
    carries on that trip time."""
    if bus is None:
        return (
            "NO_BUS",
            f"{route_name} has no bus on the {trip_words(trip_name)}. "
            "Give it one in the Schedule first.",
        )
    if riders >= bus["seats"]:
        return (
            "BUS_FULL",
            f"{bus['number']} on {route_name} has no free seat on the {trip_words(trip_name)}.",
        )
    return None


def option_order(option):
    """Nearest routes first (decided 7 Dec 2026): a route with a stop to
    share within 100 m naturally leads. A full bus doesn't move a route
    down the list; the card marks it and Save refuses it."""
    return (option["stop"]["metres"], option["route"]["name"].lower())
