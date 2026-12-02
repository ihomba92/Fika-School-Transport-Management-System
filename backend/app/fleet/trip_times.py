"""Trip time rules, ported from the front end's src/lib/trip-times.js.

Every function takes trip times in the contract's shape, the dicts that
`TripTime.to_dict()` returns:
    {"id", "name", "run": "morning" | "evening", "time": "06:00",
     "firstGrade", "lastGrade"}
so Flask and the front end can be tested with the same cases
(tests/test_trip_time_rules.py mirrors src/lib/trip-times.test.js).
"""

from zoneinfo import ZoneInfo

from app.models.fleet import GRADES

RUNS = ["morning", "evening"]
NAIROBI = ZoneInfo("Africa/Nairobi")

# A trip counts as "on now" for this long after it starts; after that the
# next trip of the day is shown.
ON_FOR_MINUTES = 120


def grade_index(grade):
    """Position in GRADES, or -1 for a grade Fika doesn't know."""
    return GRADES.index(grade) if grade in GRADES else -1


def covers_grade(trip, grade):
    index = grade_index(grade)
    return index != -1 and grade_index(trip["firstGrade"]) <= index <= grade_index(
        trip["lastGrade"]
    )


def to_minutes(clock):
    """'06:45' → 405."""
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


def to_clock(total_minutes):
    """405 → '06:45'."""
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def sort_trips(trips):
    """Pickups first, then drop-offs, each by time."""
    return sorted(trips, key=lambda t: (RUNS.index(t["run"]), to_minutes(t["time"])))


def trip_for(trips, run, grade):
    """The trip a child of `grade` rides on `run`, or None."""
    return next((t for t in trips if t["run"] == run and covers_grade(t, grade)), None)


def nairobi_minutes(now):
    """Minutes since midnight in Nairobi, for a timezone-aware `now`."""
    local = now.astimezone(NAIROBI)
    return local.hour * 60 + local.minute


def current_trip(trips, now):
    """The trip on now, or the next one today; late in the day, the last one.

    None when there are no trip times.
    """
    by_time = sorted(trips, key=lambda t: to_minutes(t["time"]))
    minutes = nairobi_minutes(now)
    started = [t for t in by_time if to_minutes(t["time"]) <= minutes]
    if started and minutes - to_minutes(started[-1]["time"]) < ON_FOR_MINUTES:
        return started[-1]
    upcoming = [t for t in by_time if to_minutes(t["time"]) > minutes]
    if upcoming:
        return upcoming[0]
    return by_time[-1] if by_time else None


def grade_range(trip):
    """'PP1 – Grade 3', 'Grade 5', or 'All grades'."""
    first, last = trip["firstGrade"], trip["lastGrade"]
    if first == last:
        return first
    if first == GRADES[0] and last == GRADES[-1]:
        return "All grades"
    return f"{first} – {last}"


def check_trip_times(trips):
    """Problems with a list of trip times, before it is saved.

    errors  {trip id: message}  two pickups (or drop-offs) share a grade, so
                                a child's trip would be unclear
    notes   [message]           grades with no pickup or no drop-off: those
                                children have no bus on that run
    """
    errors = {}
    for run in RUNS:
        on_run = [t for t in trips if t["run"] == run]
        for index, trip in enumerate(on_run):
            clash = next(
                (
                    other
                    for other in on_run[:index]
                    if any(covers_grade(trip, g) and covers_grade(other, g) for g in GRADES)
                ),
                None,
            )
            if clash:
                errors[trip["id"]] = (
                    f"Shares grades with {clash['name']}. "
                    f"Each grade can have only one {_what(run)} time."
                )

    notes = []
    for run in RUNS:
        missing = [g for g in GRADES if trip_for(trips, run, g) is None]
        if missing:
            notes.append(f"No {_what(run)} time for {_list_grades(missing)}.")
    return {"errors": errors, "notes": notes}


def _what(run):
    return "pickup" if run == "morning" else "drop-off"


def _list_grades(grades):
    if len(grades) == 1:
        return grades[0]
    return f"{', '.join(grades[:-1])} and {grades[-1]}"
