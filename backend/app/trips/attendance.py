"""Who is absent for the day (Module 6, Part 1, decided 10 Dec 2026), as the
contract's StudentToday.absence, and the writes that keep it in step with
the driver's marks."""

from app.extensions import db
from app.models import Absence, AbsentAt, Bus
from app.trips.rules import iso


def absence_on(day, student_id):
    return db.session.get(Absence, (day, student_id))


def absences_on(day, student_ids):
    """{student id: Absence} for those absent or cleared on `day`."""
    if not student_ids:
        return {}
    rows = db.session.scalars(
        db.select(Absence).where(Absence.date == day, Absence.student_id.in_(student_ids))
    )
    return {a.student_id: a for a in rows}


def as_reason_input(absence):
    """What rules.absent_reason reads."""
    if absence is None:
        return None
    return {
        "at": absence.at.value,
        "tripKey": absence.trip.key if absence.trip else None,
        "cleared": not absence.is_absent,
    }


def absence_json(absence):
    """The contract's StudentToday.absence, or None."""
    if absence is None:
        return None
    trip = absence.trip
    bus = db.session.get(Bus, trip.bus_id) if trip else None
    return {
        "studentId": absence.student_id,
        "date": absence.date.isoformat(),
        "at": absence.at.value,
        "busId": trip.bus_id if trip else "",
        "tripId": trip.key if trip else "",
        "markedAt": iso(absence.marked_at),
        "clearedAt": iso(absence.cleared_at),
        "busNumber": bus.number if bus else "",
    }


def mark_absent(day, student_id, where, trip, at):
    """Absent for the rest of `day`: a new row, or the day's row again after
    the office cleared it."""
    found = absence_on(day, student_id)
    if found is None:
        db.session.add(
            Absence(date=day, student_id=student_id, at=where, trip_id=trip.id, marked_at=at)
        )
    elif not found.is_absent or found.trip_id != trip.id or found.at != where:
        found.mark_again(at, where, trip.id)


def unmark_absent(day, student_id, where, trip):
    """The driver undid (or changed) the mark that made them absent: the
    absence goes, but only the one this trip and step made."""
    found = absence_on(day, student_id)
    if found is not None and found.trip_id == trip.id and found.at == where:
        db.session.delete(found)


PICKUP, BOARDING = AbsentAt.PICKUP, AbsentAt.BOARDING
