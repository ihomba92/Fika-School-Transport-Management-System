"""Rules for changing a child, decided with the school on 3 Dec 2026:

- name and grade: the parent can change them only while the child is an
  application; after that the office corrects them and the grade moves up
  once a year;
- plan: once a month (FR-2.4); pickup and drop-off places: once a month,
  separately (FR-2.2);
- photo: once a year after acceptance, so it stays recent.

And for the office's decisions (Part 2): the dates and trip times an
application card shows, and the order of the two lists.

The first plan, places and photo never count. Pure functions: the routes
pass in what is saved and what was sent, and turn a message into a 409.
"""

import calendar
from datetime import date

from app.fleet.trip_times import NAIROBI, trip_for
from app.models.students import PlaceKind, Plan, Stage

# ── Which places a plan needs ─────────────────────────────────────────────


def places_needed(plan):
    """[PICKUP], [DROPOFF] or both: a morning run needs a pickup, an evening
    run a drop-off (FR-2.4)."""
    return [PlaceKind.PICKUP if run == "morning" else PlaceKind.DROPOFF for run in Plan(plan).runs]


def same_pin(old, new):
    """Whether a place's pin stayed where it was (to about 10 cm). A moved pin
    loses its stop: the office has to give it a new one."""
    return round(old[0], 6) == round(new[0], 6) and round(old[1], 6) == round(new[1], 6)


# ── When a change is allowed again ────────────────────────────────────────


def add_months(day, months):
    """3 Dec → 3 Jan; 31 Jan → 28 (or 29) Feb, the last day of a short month."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def next_allowed(last_changed_at, months):
    """The first day a change is allowed again, in Nairobi; None if it already is."""
    if last_changed_at is None:
        return None
    return add_months(last_changed_at.astimezone(NAIROBI).date(), months)


def long_date(day):
    """date(2027, 1, 3) → '3 Jan 2027'."""
    return f"{day.day} {day.strftime('%b %Y')}"


def first_name(name):
    return name.split()[0]


# ── Checking a parent's change ────────────────────────────────────────────


def is_accepted(stage):
    """Accepted by the office, so the limits apply. A declined child never
    was: the parent can correct anything and send it again."""
    return stage in (Stage.NEEDS_ROUTE, Stage.ON_ROUTE)


def locked_change(stage, saved, sent):
    """A message if the parent changes the name or grade after acceptance."""
    if not is_accepted(stage):
        return None
    if sent["name"] != saved["name"] or sent["grade"] != saved["grade"]:
        return (
            f"{first_name(saved['name'])}'s name and grade can't be changed after the office "
            "has accepted them. Ask the transport office to correct them."
        )
    return None


def limit_message(what, child_name, last_changed_at, months, now):
    """A message if `what` changed too recently, or None.

    what  'plan' | 'places' | 'photo'
    """
    allowed_from = next_allowed(last_changed_at, months)
    if allowed_from is None or now.astimezone(NAIROBI).date() >= allowed_from:
        return None
    child = first_name(child_name)
    changed_on = long_date(last_changed_at.astimezone(NAIROBI).date())
    again = long_date(allowed_from)
    return {
        "plan": f"You changed {child}'s plan on {changed_on}. "
        f"You can change it again from {again}.",
        "places": f"You changed {child}'s pickup or drop-off on {changed_on}. "
        f"You can change them again from {again}.",
        "photo": f"You replaced {child}'s photo on {changed_on}. "
        f"You can replace it again from {again}.",
    }[what]


def places_changed(saved_places, sent_places):
    """Whether the parent changed a pickup or drop-off they already had: a
    moved pin, a new address or a new landmark. {kind: dict} on both sides.

    A place added or dropped because the plan changed (both ways → morning
    only drops the drop-off) is part of the plan change, so it doesn't use
    up the places' month as well.
    """
    return any(
        not same_pin(saved_places[k]["position"], sent_places[k]["position"])
        or saved_places[k]["address"] != sent_places[k]["address"]
        or (saved_places[k].get("landmark") or None) != (sent_places[k].get("landmark") or None)
        for k in saved_places.keys() & sent_places.keys()
    )


# ── Applications (Part 2) ─────────────────────────────────────────────────


def nairobi_day(moment):
    """The Nairobi date of a moment, "2026-12-03", or None. An application
    sent at 01:30 Nairobi time (22:30 UTC the day before) was sent today."""
    return moment.astimezone(NAIROBI).date().isoformat() if moment else None


def plan_trips(plan, grade, trips):
    """The trip times a child of `grade` would ride on each run of `plan`:
    {"morning": {"name", "time"} or None, "evening": ...}. None for a run
    outside the plan, or when no trip time covers the grade; Accept still
    works then (decided 3 Dec 2026), and the card says so."""
    runs = Plan(plan).runs

    def named(run):
        trip = trip_for(trips, run, grade) if run in runs else None
        return {"name": trip["name"], "time": trip["time"]} if trip else None

    return {"morning": named("morning"), "evening": named("evening")}


def oldest_first(applications):
    """Pending applications: whoever has waited longest at the top."""
    return sorted(applications, key=lambda s: (s.applied_at, s.id))


def newest_decision_first(applications):
    """Declined applications: all of them, the latest decision at the top
    (decided 3 Dec 2026), so an old one can still be reopened."""
    return sorted(applications, key=lambda s: (-s.decided_at.timestamp(), s.id))
