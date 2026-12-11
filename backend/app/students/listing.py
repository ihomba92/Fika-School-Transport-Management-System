"""The office's Students page (Module 2, Part 3): the search and filters of
`lib/student-filters.js` as SQL, the order, the pages, and each bus's
riders per trip time.

The front end's filter function is the reference: the same words find the
same students here, only the database does the work, so a school of a
thousand children still answers quickly.
"""

import re

from sqlalchemy import String, case, cast, func, or_

from app.fleet.trip_times import trip_for
from app.models import GRADES, Plan, Stage, Student, User

ALL = "all"
NEEDS_ROUTE = "needs-route"
ACCEPTED = (Stage.NEEDS_ROUTE, Stage.ON_ROUTE)


def normalise(text):
    """Lower case without spaces, and a leading 0 dropped before a digit,
    so "0722 118" finds "+254722118340" and "jane m" finds "Jane Mwangi"."""
    text = re.sub(r"\s+", "", (text or "").lower())
    return re.sub(r"^0(?=\d)", "", text)


def _squashed(column):
    """The column as `normalise` would write it (without the 0 rule, which
    only applies to what is typed)."""
    # The grade is a database enum: read it as text first.
    return func.lower(func.regexp_replace(cast(column, String), r"\s", "", "g"))


def _escaped(query):
    """`query` safe inside LIKE: % and _ are letters here, not wildcards."""
    return query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_condition(search):
    """Name, grade, guardian name or guardian phone contains the search.
    None when there is nothing to search for."""
    query = normalise(search)
    if not query:
        return None
    pattern = f"%{_escaped(query)}%"
    columns = (Student.name, Student.grade, User.name, User.phone)
    return or_(*(_squashed(c).like(pattern, escape="\\") for c in columns))


def filter_conditions(filters, today=None):
    """Every filter that isn't `all`, as conditions to AND together.
    Expects the values checked already (Step 4's schema)."""
    # Students: accepted and placed at least once (Part 4). An accepted child
    # still waiting for a first route is on New applications instead.
    conditions = [Student.stage.in_(ACCEPTED), Student.joined_at.is_not(None)]
    found = search_condition(filters.get("search"))
    if found is not None:
        conditions.append(found)
    if filters.get("grade", ALL) != ALL:
        conditions.append(Student.grade == filters["grade"])
    if filters.get("plan", ALL) != ALL:
        conditions.append(Student.plan == Plan(filters["plan"]))
    route = filters.get("route", ALL)
    if route == NEEDS_ROUTE:
        conditions.append(Student.stage == Stage.NEEDS_ROUTE)
    elif route != ALL:
        # On that route for the morning, the evening or both.
        conditions.append((Student.morning_route_id == route) | (Student.evening_route_id == route))
    if filters.get("fees", ALL) != ALL:
        # Fees are worked out from the term, not stored, so the billed
        # students with that status are found first (Module 7).
        from app.clock import now
        from app.payments.billing import fee_book
        from app.payments.fees import NAIROBI

        day = today or now().astimezone(NAIROBI).date()
        conditions.append(Student.id.in_(fee_book(day).ids_with_status(filters["fees"])))
    return conditions


def list_order():
    """Students waiting for a route first, since they need the office, then
    A–Z by name; the id keeps namesakes in the same order on every page."""
    return (
        case((Student.stage == Stage.NEEDS_ROUTE, 0), else_=1),
        func.lower(Student.name),
        Student.id,
    )


def page_window(page, per_page, matching):
    """(offset, page) for one page. A page past the end shows the last one,
    as the screen does when a filter leaves fewer pages."""
    pages = max(1, -(-matching // per_page))
    page = min(max(page, 1), pages)
    return (page - 1) * per_page, page


def school_order(grades):
    """Grades in school order, once each, for the grade filter."""
    present = set(grades)
    return [g for g in GRADES if g in present]


def bus_loads(riders, trips):
    """Students per trip time on each bus: {bus id: {trip time id: count}}.
    `riders` are (grade, plan, morning bus id, evening bus id), the buses
    worked out from the Schedule. A child rides the trip time their grade
    takes on each run of their plan."""
    loads = {}
    for grade, plan, morning_bus, evening_bus in riders:
        runs = Plan(plan).runs
        for run, bus in (("morning", morning_bus), ("evening", evening_bus)):
            trip = trip_for(trips, run, grade) if bus and run in runs else None
            if trip:
                per_trip = loads.setdefault(bus, {})
                per_trip[trip["id"]] = per_trip.get(trip["id"], 0) + 1
    return loads
