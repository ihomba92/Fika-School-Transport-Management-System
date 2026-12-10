"""Waiting for a route (Modules 4 and 5, Part 3): students taken off a route,
grouped by where they live, and how a whole group would go on each route.

Pure, like placement.py: the routes read the database once and pass in the
contract's dicts (tests/test_groups.py).

A waiting student:
    {"id", "name", "grade", "plan",
     "pickup": {"position", "address"} | None,    # morning run
     "dropoff": {"position", "address"} | None}   # evening run

Two distances, two jobs. A child joins a group when their home pin is within
1.5 km of anyone in it (GROUP_METRES, as lib/grouping.js): that only decides
which children the Routes page suggests together. When the group is placed,
each child still gets a stop within 100 m of their own pin
(placement.SHARE_METRES), shared or new, as on the student's page.
"""

from collections import Counter

from app.fleet.trip_times import trip_for
from app.geo import metres
from app.students.placement import (
    FAR_METRES,
    insert_stop,
    km,
    nearest_metres,
    shared_stop,
    stop_name,
    trip_words,
)

GROUP_METRES = 1500
# A group this big could fill a bus of its own (FR-3.3).
OWN_BUS_SIZE = 15

PLAN_RUNS = {"both": ("morning", "evening"), "morning": ("morning",), "evening": ("evening",)}
PIN_OF_RUN = {"morning": "pickup", "evening": "dropoff"}
POINT_WORDS = {"morning": "pickup", "evening": "drop-off"}


# ── Groups ────────────────────────────────────────────────────────────────


def home_pin(student):
    """Where a child lives for grouping: the pickup pin, or the drop-off pin
    on an evening-only plan."""
    place = student["pickup"] if student["plan"] != "evening" else student["dropoff"]
    return place["position"]


def area_of(address):
    """ "Argwings Kodhek Rd, Kilimani, Nairobi" → "Kilimani": the part after
    the street; the street itself when there is nothing else."""
    parts = [p.strip() for p in (address or "").split(",") if p.strip()]
    if len(parts) >= 2 and parts[1].lower() != "nairobi":
        return parts[1]
    return parts[0] if parts else "Nairobi"


def group_id(students):
    """The students' ids, sorted, joined with "+": a group that gains or
    loses a child gets a new id, so a dismissal no longer hides it."""
    return "+".join(sorted(s["id"] for s in students))


def group_by_area(waiting):
    """Children whose home pins are within 1.5 km of anyone in a group join
    it; a child near two groups joins them into one. Biggest groups first,
    then by area; children by name.

    Returns [{"id", "area", "students", "spreadKm"}]."""
    groups = []
    for student in waiting:
        pin = home_pin(student)
        near = [g for g in groups if any(metres(home_pin(o), pin) <= GROUP_METRES for o in g)]
        for g in near:
            groups.remove(g)
        groups.append([m for g in near for m in g] + [student])

    found = []
    for members in groups:
        members = sorted(members, key=lambda s: (s["name"].lower(), s["id"]))
        pins = [home_pin(s) for s in members]
        spread = max((metres(a, b) for a in pins for b in pins), default=0)
        areas = Counter(area_of(home_place(s)["address"]) for s in members)
        area = min(areas, key=lambda a: (-areas[a], a))
        found.append(
            {
                "id": group_id(members),
                "area": area,
                "students": members,
                "spreadKm": round(spread / 1000, 1),
            }
        )
    return sorted(found, key=lambda g: (-len(g["students"]), g["area"], g["id"]))


def home_place(student):
    return student["pickup"] if student["plan"] != "evening" else student["dropoff"]


def group_needs(students, trips):
    """{trip id: children} the group adds to each trip time, 0 for the rest."""
    needs = {t["id"]: 0 for t in trips}
    for student in students:
        for run in PLAN_RUNS[student["plan"]]:
            trip = trip_for(trips, run, student["grade"])
            if trip is not None:
                needs[trip["id"]] += 1
    return needs


def can_fill_bus(students):
    return len(students) >= OWN_BUS_SIZE


# ── One route for a whole group ───────────────────────────────────────────


def run_pin(student, run):
    """The pin a run uses: the drop-off pin on the evening, or the pickup
    when the child gets off where they got on."""
    return student[PIN_OF_RUN[run]] or student["pickup"]


def where_they_go(stops, students):
    """Each child's stop on the route, as approving would make them, in name
    order: a stop within 100 m is shared, otherwise a new one goes where it
    adds least, and the next child can share it. The pickup and drop-off at
    one pin are one stop.

    Returns (stops with the new ones, {(student id, run): stretch}, new stops).
    """
    stops = list(stops)
    stretch_of, added = {}, 0
    for student in students:
        for run in PLAN_RUNS[student["plan"]]:
            place = run_pin(student, run)
            stop, _ = shared_stop(stops, place["position"])
            if stop is None:
                stops, stop = insert_stop(stops, place["position"], stop_name(place.get("address")))
                stop["id"] = f"new-{added}"
                added += 1
            stretch_of[(student["id"], run)] = stop.get("stretch", 1)
    return stops, stretch_of, added


def farthest(stops, students):
    """The pin the route passes farthest from: (metres, student, run)."""
    best = None
    for student in students:
        for run in PLAN_RUNS[student["plan"]]:
            distance = nearest_metres(stops, run_pin(student, run)["position"])
            if best is None or distance > best[0]:
                best = (distance, student, run)
    return best or (0, None, None)


def far_words(distance, student, run):
    """ "Baraka's pickup is 2.1 km from this route." beyond 1.5 km, or None."""
    if student is None or distance <= FAR_METRES:
        return None
    first = student["name"].split()[0]
    return f"{first}'s {POINT_WORDS[run]} is {km(distance)} from this route."


def group_option(route, students, trips, on_routes, loads, buses):
    """How the whole group would go on `route` (the contract's GroupOption).

    route      the contract's Route: id, name, stops in pickup order, the
               school last
    on_routes  {(route id, stretch, trip id): bus id}, the Schedule today
    loads      {(route id, stretch, trip id): riders already on that bus}
    buses      {bus id: {"id", "number", "seats"}}
    """
    _, stretch_of, new_stops = where_they_go(route["stops"], students)
    needs, no_trip = {}, None
    for student in students:
        for run in PLAN_RUNS[student["plan"]]:
            trip = trip_for(trips, run, student["grade"])
            if trip is None:
                no_trip = no_trip or (student, run)
                continue
            key = (trip["id"], stretch_of[(student["id"], run)])
            needs[key] = needs.get(key, 0) + 1

    order = {t["id"]: i for i, t in enumerate(trips)}
    by_id = {t["id"]: t for t in trips}
    seats = []
    for trip_id, stretch in sorted(needs, key=lambda k: (order[k[0]], k[1])):
        trip = by_id[trip_id]
        bus_id = on_routes.get((route["id"], stretch, trip_id))
        bus = buses.get(bus_id) if bus_id else None
        taken = loads.get((route["id"], stretch, trip_id), 0)
        seats.append(
            {
                "trip": {"id": trip["id"], "name": trip["name"], "time": trip["time"]},
                "stretch": stretch,
                "bus": bus,
                "free": max(bus["seats"] - taken, 0) if bus else 0,
                "needs": needs[(trip_id, stretch)],
            }
        )

    problem = "NO_TRIP" if no_trip else None
    for entry in seats:
        if problem:
            break
        if entry["bus"] is None:
            problem = "NO_BUS"
        elif entry["free"] < entry["needs"]:
            problem = "BUS_FULL"

    distance, student, run = farthest(route["stops"], students)
    return {
        "route": {"id": route["id"], "name": route["name"]},
        "metres": distance,
        "newStops": new_stops,
        "seats": seats,
        "fits": problem is None,
        "problem": problem,
        "warning": far_words(distance, student, run),
    }


def option_order(option):
    """Routes the group fits on first, then nearest, then by name."""
    return (not option["fits"], option["metres"], option["route"]["name"].lower())


def refusal(option, students, trips):
    """Why approving onto this option is refused: (code, message), or None.
    The first problem, as `problem` says."""
    problem = option["problem"]
    if problem is None:
        return None
    if problem == "NO_TRIP":
        for student in students:
            for run in PLAN_RUNS[student["plan"]]:
                if trip_for(trips, run, student["grade"]) is None:
                    return (
                        "NO_TRIP",
                        f"No trip time covers {student['grade']} on the "
                        f"{POINT_WORDS[run]} yet. Add one in Fleet first.",
                    )
    route = option["route"]["name"]
    for entry in option["seats"]:
        trip = trip_words(entry["trip"]["name"])
        where = f"the {trip}"
        if entry["stretch"] > 1:
            where = f"stretch {entry['stretch']} of the {trip}"
        if entry["bus"] is None:
            return ("NO_BUS", f"{route} has no bus on {where}. Give it one in the Schedule first.")
        if entry["free"] < entry["needs"]:
            free = entry["free"]
            seats = "free seat" if free == 1 else "free seats"
            return (
                "BUS_FULL",
                f"{entry['bus']['number']} has {free} {seats} on {where}, not {entry['needs']}.",
            )
    return None
