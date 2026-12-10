"""What the driver's phone sends (app/trips/schemas.py)."""

import pytest
from marshmallow import ValidationError

from app.trips.schemas import (
    BoardingMarkSchema,
    DriverPhoneSchema,
    StopMarkSchema,
    check_mark_for_kind,
)


def problems(schema, body):
    with pytest.raises(ValidationError) as error:
        schema().load(body)
    return {k: v[0] for k, v in error.value.messages.items()}


@pytest.mark.parametrize("mark", ["picked-up", "dropped-off", "absent"])
def test_a_stop_takes_its_three_marks(mark):
    assert StopMarkSchema().load({"mark": mark}) == {"mark": mark}


@pytest.mark.parametrize("body", [{}, {"mark": None}, {"mark": "boarded"}, {"mark": 3}])
def test_anything_else_at_a_stop_is_refused(body):
    assert problems(StopMarkSchema, body) == {"mark": "Choose picked up, dropped off or absent."}


def test_the_boarding_check_takes_boarded_or_missing():
    assert BoardingMarkSchema().load({"mark": " missing "}) == {"mark": "missing"}
    assert problems(BoardingMarkSchema, {"mark": "absent"}) == {
        "mark": "Choose boarded or missing."
    }


def test_a_mark_must_fit_the_kind_of_trip():
    check_mark_for_kind("morning", "picked-up")
    check_mark_for_kind("morning", "absent")
    check_mark_for_kind("evening", "dropped-off")
    with pytest.raises(ValidationError) as error:
        check_mark_for_kind("morning", "dropped-off")
    assert error.value.messages == {"mark": ["This is a pickup: mark picked up or absent."]}
    with pytest.raises(ValidationError) as error:
        check_mark_for_kind("evening", "picked-up")
    assert error.value.messages == {"mark": ["This is a drop-off: mark dropped off."]}


def test_a_driver_changes_only_their_phone():
    assert DriverPhoneSchema().load({"phone": "0712 345 678"}) == {"phone": "+254712345678"}
    assert problems(DriverPhoneSchema, {"phone": "12345"}) == {
        "phone": "Enter a Kenyan mobile number, for example 712 345 678"
    }
    # The office keeps their name; a name sent along is ignored.
    assert DriverPhoneSchema().load({"phone": "712345678", "name": "X"}) == {
        "phone": "+254712345678"
    }
