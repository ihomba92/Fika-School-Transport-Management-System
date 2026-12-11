"""The Fee settings form, checked on the server (Module 7, Part 1): the
same messages as src/lib/validation/term-schema.js."""

from datetime import date

import pytest
from marshmallow import ValidationError

from app.payments.schemas import TermFormSchema

GOOD = {
    "opens": "2027-01-04",
    "closes": "2027-04-01",
    "fee": 15000,
    "dueDates": ["2027-01-01", "2027-02-01", "2027-03-01"],
}


def load(**change):
    return TermFormSchema().load({**GOOD, **change})


def errors(**change):
    with pytest.raises(ValidationError) as caught:
        load(**change)
    return caught.value.messages


def test_a_good_term_loads_as_dates_and_a_number():
    assert load() == {
        "opens": date(2027, 1, 4),
        "closes": date(2027, 4, 1),
        "fee": 15000,
        "due_dates": [date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)],
    }


@pytest.mark.parametrize("typed", ["15000", "15,000", " 15 000 ", 15000.0])
def test_the_fee_as_the_form_types_it(typed):
    assert load(fee=typed)["fee"] == 15000


@pytest.mark.parametrize(
    ("fee", "message"),
    [
        ("", "Enter the fee"),
        (None, "Enter the fee"),
        ("fifteen", "Enter the fee in shillings, like 15000"),
        (True, "Enter the fee in shillings, like 15000"),
        (15000.5, "Use whole shillings"),
        (998, "The fee is at least KES 1,000"),
        (200002, "Check the fee: at most KES 200,000"),
        (15001, "Use an even amount, so the one-way fee is whole shillings"),
    ],
)
def test_fee_messages(fee, message):
    assert errors(fee=fee) == {"fee": [message]}


def test_missing_everything():
    with pytest.raises(ValidationError) as caught:
        TermFormSchema().load({})
    assert caught.value.messages == {
        "opens": ["Choose the opening date"],
        "closes": ["Choose the closing date"],
        "fee": ["Enter the fee"],
        "dueDates": ["Add at least one due date"],
    }


def test_dates_must_be_dates():
    assert errors(opens="4 Jan", closes="2027-02-30") == {
        "opens": ["Choose the opening date"],
        "closes": ["Choose the closing date"],
    }
    assert errors(dueDates=["2027-01-01", ""]) == {"dueDates": {1: ["Choose the due date"]}}


def test_one_to_three_instalments():
    assert errors(dueDates=[]) == {"dueDates": ["Add at least one due date"]}
    four = ["2027-01-01", "2027-02-01", "2027-03-01", "2027-03-15"]
    assert errors(dueDates=four) == {"dueDates": ["Use at most three instalments"]}


def test_closing_after_opening():
    assert errors(closes="2027-01-04", dueDates=["2027-01-01"]) == {
        "closes": ["Make this after the opening date"]
    }


def test_due_dates_in_order_and_inside_the_term():
    assert errors(dueDates=["2027-02-01", "2027-02-01", "2027-04-02"]) == {
        "dueDates": {
            1: ["Make this after the instalment before"],
            2: ["Make this before the term closes"],
        }
    }


def test_the_first_due_date_at_most_a_month_early():
    assert load(dueDates=["2026-12-04"])["due_dates"] == [date(2026, 12, 4)]  # 31 days
    assert errors(dueDates=["2026-12-03"]) == {
        "dueDates": {0: ["Make this no more than a month before the term opens"]}
    }


def test_the_dates_are_checked_even_when_the_fee_is_wrong():
    assert errors(fee="", closes="2027-01-01", dueDates=["2027-01-01"]) == {
        "fee": ["Enter the fee"],
        "closes": ["Make this after the opening date"],
    }
