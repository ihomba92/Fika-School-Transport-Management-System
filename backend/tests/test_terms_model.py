"""School terms (Module 7, Part 1): the table and finding the current term.
The default terms are added for every test (conftest.py)."""

from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Term, current_term, overlapping_term


def test_the_default_terms_are_2026_and_2027():
    ids = db.session.scalars(db.select(Term.id).order_by(Term.opens)).all()
    assert ids == ["2026-1", "2026-2", "2026-3", "2027-1", "2027-2", "2027-3"]
    term = db.session.get(Term, "2027-1")
    assert term.name == "Term 1 · 2027"
    assert term.due_dates == [date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)]


@pytest.mark.parametrize(
    ("today", "term_id"),
    [
        (date(2026, 9, 15), "2026-3"),  # open today
        (date(2026, 8, 31), "2026-3"),  # opening day
        (date(2026, 10, 23), "2026-3"),  # closing day
        (date(2026, 12, 11), "2027-1"),  # holiday: the next to open
        (date(2027, 4, 10), "2027-2"),  # holiday between terms
        (date(2025, 6, 1), "2026-1"),  # before every term
        (date(2028, 3, 1), "2027-3"),  # after every term: the last
    ],
)
def test_current_term(today, term_id):
    assert current_term(today).id == term_id


def test_no_terms_means_no_current_term():
    db.session.execute(db.delete(Term))
    assert current_term(date(2026, 12, 11)) is None


def test_status():
    term = db.session.get(Term, "2027-1")
    assert term.status(date(2026, 12, 11)) == "upcoming"
    assert term.status(date(2027, 1, 4)) == "current"
    assert term.status(date(2027, 4, 1)) == "current"
    assert term.status(date(2027, 4, 2)) == "closed"


def test_overlapping_term():
    # Term 1 · 2027 moved to close inside Term 2.
    assert overlapping_term(date(2027, 1, 4), date(2027, 4, 30), "2027-1").id == "2027-2"
    # Its own dates don't count against it.
    assert overlapping_term(date(2027, 1, 4), date(2027, 4, 1), "2027-1") is None
    # The holiday is free.
    assert overlapping_term(date(2027, 4, 5), date(2027, 4, 20)) is None


@pytest.mark.parametrize(
    "change",
    [
        {"closes": date(2027, 1, 4)},  # closes on opening day
        {"fee": 999},
        {"fee": 15001},  # odd: the one-way fee wouldn't be whole shillings
        {"fee": 200002},
        {"due_dates": []},
        {"due_dates": [date(2027, 1, 1)] * 4},
        {"number": 4},
    ],
)
def test_the_table_refuses_a_bad_term(change):
    term = db.session.get(Term, "2027-1")
    for key, value in change.items():
        setattr(term, key, value)
    with pytest.raises(IntegrityError):
        db.session.commit()
