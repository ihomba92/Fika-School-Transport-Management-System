"""The rules for changing a child (decided with the school on 3 Dec 2026)."""

from datetime import date, datetime
from types import SimpleNamespace

from app.models.students import PlaceKind, Stage
from app.students.rules import (
    add_months,
    limit_message,
    locked_change,
    nairobi_day,
    newest_decision_first,
    oldest_first,
    places_changed,
    places_needed,
    plan_trips,
    same_pin,
)


def nairobi(day, clock="12:00"):
    return datetime.fromisoformat(f"{day}T{clock}:00+03:00")


# ── Which places a plan needs ─────────────────────────────────────────────


def test_a_plan_needs_a_place_for_each_of_its_runs():
    assert places_needed("both") == [PlaceKind.PICKUP, PlaceKind.DROPOFF]
    assert places_needed("morning") == [PlaceKind.PICKUP]
    assert places_needed("evening") == [PlaceKind.DROPOFF]


def test_a_pin_counts_as_moved_beyond_about_10_cm():
    assert same_pin([-1.2902, 36.78], [-1.29020004, 36.78])
    assert not same_pin([-1.2902, 36.78], [-1.2903, 36.78])


# ── Months ────────────────────────────────────────────────────────────────


def test_a_month_later_is_the_same_day_or_the_months_last():
    assert add_months(date(2026, 12, 3), 1) == date(2027, 1, 3)
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)  # leap year
    assert add_months(date(2026, 12, 3), 12) == date(2027, 12, 3)


# ── Name and grade ────────────────────────────────────────────────────────

saved = {"name": "Wanjiku Mwangi", "grade": "Grade 4"}


def test_an_application_can_correct_its_name_and_grade():
    sent = {"name": "Wanjiku W. Mwangi", "grade": "Grade 5"}
    assert locked_change(Stage.APPLIED, saved, sent) is None
    # A declined child was never accepted: the parent corrects it and sends it again.
    assert locked_change(Stage.DECLINED, saved, sent) is None


def test_after_acceptance_name_and_grade_are_the_offices():
    assert locked_change(Stage.ON_ROUTE, saved, dict(saved)) is None
    message = locked_change(Stage.NEEDS_ROUTE, saved, {**saved, "grade": "Grade 5"})
    assert message == (
        "Wanjiku's name and grade can't be changed after the office has accepted them. "
        "Ask the transport office to correct them."
    )


# ── Once a month, once a year ─────────────────────────────────────────────


def test_the_first_change_is_always_allowed():
    assert limit_message("plan", "Wanjiku Mwangi", None, 1, nairobi("2026-12-03")) is None


def test_the_plan_can_change_again_a_month_later():
    changed = nairobi("2026-12-03", "09:00")
    assert limit_message("plan", "Wanjiku Mwangi", changed, 1, nairobi("2026-12-20")) == (
        "You changed Wanjiku's plan on 3 Dec 2026. You can change it again from 3 Jan 2027."
    )
    assert (
        limit_message("plan", "Wanjiku Mwangi", changed, 1, nairobi("2027-01-03", "00:01")) is None
    )


def test_places_have_their_own_month():
    changed = nairobi("2026-12-03")
    assert limit_message("places", "Baraka Mwangi", changed, 1, nairobi("2026-12-10")) == (
        "You changed Baraka's pickup or drop-off on 3 Dec 2026. "
        "You can change them again from 3 Jan 2027."
    )


def test_the_photo_once_a_year():
    changed = nairobi("2026-12-03")
    assert limit_message("photo", "Wanjiku Mwangi", changed, 12, nairobi("2027-06-01")) == (
        "You replaced Wanjiku's photo on 3 Dec 2026. You can replace it again from 3 Dec 2027."
    )
    assert limit_message("photo", "Wanjiku Mwangi", changed, 12, nairobi("2027-12-03")) is None


def test_days_are_counted_in_nairobi():
    # 22:30 UTC on 2 Dec is 01:30 on 3 Dec in Nairobi.
    changed = datetime.fromisoformat("2026-12-02T22:30:00+00:00")
    message = limit_message("plan", "Wanjiku Mwangi", changed, 1, nairobi("2026-12-04"))
    assert "on 3 Dec 2026" in message and "from 3 Jan 2027" in message


# ── What counts as changing the places ────────────────────────────────────

home = {"address": "Argwings Kodhek Rd", "landmark": "Green gate", "position": [-1.2902, 36.78]}


def test_unchanged_places_are_not_a_change():
    assert not places_changed({"pickup": home}, {"pickup": dict(home)})
    assert not places_changed({"pickup": home}, {"pickup": {**home, "landmark": "Green gate"}})


def test_a_moved_pin_or_new_address_is_a_change():
    assert places_changed({"pickup": home}, {"pickup": {**home, "position": [-1.29, 36.78]}})
    assert places_changed({"pickup": home}, {"pickup": {**home, "address": "Yaya Centre"}})


def test_a_place_added_or_dropped_by_a_plan_change_is_part_of_that_change():
    assert not places_changed({"pickup": home}, {"pickup": home, "dropoff": home})
    assert not places_changed({"pickup": home, "dropoff": home}, {"pickup": home})


# ── Applications (Part 2) ─────────────────────────────────────────────────

TRIPS = [
    {"id": "junior-pickup", "name": "Junior pickup", "run": "morning", "time": "06:15",
     "firstGrade": "PP1", "lastGrade": "Grade 6"},
    {"id": "senior-pickup", "name": "Senior pickup", "run": "morning", "time": "05:45",
     "firstGrade": "Grade 7", "lastGrade": "Grade 9"},
    {"id": "junior-dropoff", "name": "Junior drop-off", "run": "evening", "time": "15:30",
     "firstGrade": "PP1", "lastGrade": "Grade 6"},
]  # fmt: skip


def test_an_application_sent_after_midnight_in_nairobi_is_that_day():
    assert nairobi_day(datetime.fromisoformat("2026-12-02T22:30:00+00:00")) == "2026-12-03"
    assert nairobi_day(None) is None


def test_the_trips_a_child_would_ride_follow_plan_and_grade():
    assert plan_trips("both", "Grade 3", TRIPS) == {
        "morning": {"name": "Junior pickup", "time": "06:15"},
        "evening": {"name": "Junior drop-off", "time": "15:30"},
    }
    assert plan_trips("morning", "Grade 3", TRIPS)["evening"] is None
    assert plan_trips("evening", "Grade 3", TRIPS)["morning"] is None


def test_no_trip_time_for_the_grade_is_none_not_a_refusal():
    # No senior drop-off in this list: the card says "No trip time covers…".
    assert plan_trips("both", "Grade 8", TRIPS) == {
        "morning": {"name": "Senior pickup", "time": "05:45"},
        "evening": None,
    }


def test_pending_oldest_first_and_declined_newest_decision_first():
    def child(id, applied, decided=None):
        return SimpleNamespace(
            id=id, applied_at=nairobi(applied), decided_at=decided and nairobi(decided)
        )

    a = child("a", "2026-10-12", "2026-11-02")
    b = child("b", "2026-10-10", "2026-11-20")
    c = child("c", "2026-10-12", "2026-11-02")
    assert [s.id for s in oldest_first([a, c, b])] == ["b", "a", "c"]
    assert [s.id for s in newest_decision_first([a, c, b])] == ["b", "a", "c"]
