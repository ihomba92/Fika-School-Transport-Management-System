"""The Fleet request bodies: the same cases as the front end's
src/lib/validation/trip-time-schema.test.js, plus `run`, which only the
server checks."""

from datetime import time

import pytest
from marshmallow import ValidationError

from app.fleet.schemas import TripTimeSchema
from app.models import Run

VALID = {
    "name": " Junior pickup ",
    "run": "morning",
    "time": "08:00",
    "firstGrade": "PP1",
    "lastGrade": "Grade 3",
}


def messages(values):
    """The first message per field, as the API returns them."""
    with pytest.raises(ValidationError) as caught:
        TripTimeSchema().load(values)
    return {field: errors[0] for field, errors in caught.value.messages.items()}


def test_accepts_a_trip_time_and_tidies_the_name():
    assert TripTimeSchema().load(VALID) == {
        "name": "Junior pickup",
        "run": Run.MORNING,
        "starts_at": time(8, 0),
        "first_grade": "PP1",
        "last_grade": "Grade 3",
    }


def test_needs_a_name_and_a_real_time():
    assert messages({**VALID, "name": "  ", "time": "8am"}) == {
        "name": "Give the trip time a name, such as Junior pickup",
        "time": "Enter a time, such as 06:00",
    }
    assert messages({**VALID, "time": "24:00"}) == {"time": "Enter a time, such as 06:00"}


def test_a_name_of_at_most_40_characters():
    assert messages({**VALID, "name": "x" * 41}) == {"name": "Use at most 40 characters"}


def test_needs_the_grades_in_order():
    assert messages({**VALID, "firstGrade": "Grade 4", "lastGrade": "Grade 3"}) == {
        "lastGrade": "The last grade must come after the first"
    }


def test_needs_real_grades_and_a_run():
    assert messages({**VALID, "firstGrade": "Form 1", "run": "noon"}) == {
        "firstGrade": "Choose the first grade",
        "run": "Choose pickup or drop-off",
    }


def test_every_field_is_required():
    assert messages({}) == {
        "name": "Give the trip time a name, such as Junior pickup",
        "run": "Choose pickup or drop-off",
        "time": "Enter a time, such as 06:00",
        "firstGrade": "Choose the first grade",
        "lastGrade": "Choose the last grade",
    }
