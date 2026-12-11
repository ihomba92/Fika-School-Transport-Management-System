"""The parent's Track page (Module 6, Part 3): the trip carrying their
children, pickup or drop-off (decided 10 Dec 2026), on the map and as a few
hundred bytes for Save data mode. Built on the office's live view of the
same bus, so parents and the office never disagree."""

from flask_jwt_extended import current_user
from sqlalchemy.orm import selectinload

from app.clock import now
from app.extensions import db
from app.fleet.trip_times import NAIROBI, trip_for
from app.models import PlaceKind, Role, Stage, Student
from app.security import role_required
from app.students.buses import on_route_riders
from app.students.routes import active_trips
from app.trips import attendance
from app.trips.driver import TripView, bp, record_of
from app.trips.office import child_trip_row, live_bus
from app.trips.parents import CARRYING, pick_trip, progress_of, summarize
from app.trips.rules import at_nairobi, iso

parent_only = role_required(Role.PARENT)
PLACE_OF_RUN = {"morning": PlaceKind.PICKUP, "evening": PlaceKind.DROPOFF}
STATUS_OF = {"not-started": "not-started", "arrived": "finished"}


def family_trips(at):
    """Today's trips carrying this family's children: [{"row", "kind",
    "children", "stopId", "status", "startsAt", "view", "live", "stops"}]."""
    day = at.astimezone(NAIROBI).date()
    trips = active_trips()
    children = db.session.scalars(
        db.select(Student)
        .where(Student.parent_id == current_user.id, Student.stage == Stage.ON_ROUTE)
        .options(selectinload(Student.places))
        .order_by(Student.name)
    ).all()
    absences = attendance.absences_on(day, [c.id for c in children])
    found = {}
    for child in children:
        for run in child.plan.runs:
            absence = absences.get(child.id)
            if run == "evening" and absence is not None and absence.is_absent:
                continue  # not on the bus home today
            place = child.place(PLACE_OF_RUN[run])
            row = child_trip_row(child, run, trip_for(trips, run, child.grade), day)
            if row is None or place is None or place.stop_id is None:
                continue
            entry = found.setdefault(
                (row.trip_id, row.bus_id),
                {"row": row, "kind": run, "children": [], "stopId": place.stop_id},
            )
            entry["children"].append(child)
    if not found:
        return []
    trips_by_id = {t["id"]: t for t in trips}
    riders = on_route_riders()
    for entry in found.values():
        row = entry["row"]
        view = TripView(row, trips_by_id, riders, record_of(day, row.trip_id, row.bus_id))
        live, stops = live_bus(view, at, with_stops=True)
        entry.update(
            view=view,
            live=live,
            stops=stops,
            status=STATUS_OF.get(live["status"], "on-the-way"),
            startsAt=at_nairobi(day, view.trip_time["time"]),
        )
    return list(found.values())


def parent_trip(at):
    """The contract's ParentTrip, or None with no trip today."""
    chosen = pick_trip(family_trips(at))
    if chosen is None:
        return None
    view, live, stops = chosen["view"], chosen["live"], chosen["stops"]
    progress = progress_of(live["status"], live["stopsPassed"], live["stopCount"], live["position"])
    school = stops[-1] if chosen["kind"] == "morning" else stops[0]
    bus = live["bus"]
    return {
        "trip": {k: view.trip_time[k] for k in ("id", "name", "time")},
        "kind": chosen["kind"],
        # The driver only while the bus is on the way (FR-2.6).
        "bus": {**bus, "driver": bus["driver"] if progress["status"] == "on-the-way" else None},
        "stops": stops,
        "yourStopId": chosen["stopId"],
        "riders": [c.name.split()[0] for c in chosen["children"]],
        "school": {
            "name": school["name"],
            "detail": school.get("landmark") or "",
            "position": school["position"],
        },
        "progress": progress,
        "updatedAt": iso(at),
    }


@bp.get("/parent/trip")
@parent_only
def get_trip():
    """Polled every 10 s on the Track page; 204 with no trip today."""
    found = parent_trip(now())
    return found if found is not None else ("", 204)


@bp.get("/parent/trip/status")
@parent_only
def get_trip_status():
    """The same trip in a few hundred bytes: no route, positions or photos."""
    at = now()
    trip = parent_trip(at)
    if trip is None:
        return "", 204
    summary = summarize(trip["kind"], trip["stops"], trip["progress"], trip["yourStopId"], at)

    def stop(found):
        return {"name": found["name"], "arrivesAt": found["arrivesAt"]} if found else None

    driver = trip["bus"]["driver"]
    found = {
        "trip": trip["trip"],
        "kind": trip["kind"],
        "bus": {
            "number": trip["bus"]["number"],
            "plate": trip["bus"]["plate"],
            "driver": {"name": driver["name"], "phone": driver["phone"]}
            if driver and summary["phase"] in CARRYING
            else None,
        },
        "riders": trip["riders"],
        "summary": {
            "phase": summary["phase"],
            "minutesAway": summary.get("minutesAway"),
            "stopsAway": summary.get("stopsAway"),
        },
        "updatedAt": trip["updatedAt"],
    }
    for key in ("yourStop", "school", "firstStop", "lastPassed", "nextStop"):
        if summary.get(key):
            found["summary"][key] = stop(summary[key])
    return found
