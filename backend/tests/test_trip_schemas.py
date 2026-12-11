"""What the driver's phone sends (app/trips/schemas.py)."""

import pytest
from marshmallow import ValidationError

from app.trips.schemas import (
    BoardingMarkSchema,
    DriverPhoneSchema,
    PositionSchema,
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


# ── Positions (Part 2) ────────────────────────────────────────────────────


def test_a_position_from_the_phone():
    found = PositionSchema().load(
        {"position": [-1.2921, 36.7853], "accuracy": 8.5, "recordedAt": "2026-12-02T06:01:15+03:00"}
    )
    assert found["position"] == [-1.2921, 36.7853] and found["accuracy"] == 8.5
    assert found["recordedAt"].isoformat() == "2026-12-02T06:01:15+03:00"
    # The accuracy is optional; a UTC time is fine.
    found = PositionSchema().load(
        {"position": [-1.29, 36.78], "recordedAt": "2026-12-02T03:01:15Z"}
    )
    assert found["accuracy"] is None


@pytest.mark.parametrize(
    ("body", "field", "message"),
    [
        ({"recordedAt": "2026-12-02T06:01:15+03:00"}, "position",
         "Send the position as [latitude, longitude]."),
        ({"position": [91, 36.78], "recordedAt": "2026-12-02T06:01:15+03:00"}, "position",
         "Send the position as [latitude, longitude]."),
        ({"position": [-1.29], "recordedAt": "2026-12-02T06:01:15+03:00"}, "position",
         "Send the position as [latitude, longitude]."),
        ({"position": [-1.29, 36.78]}, "recordedAt", "Send when the position was taken."),
        ({"position": [-1.29, 36.78], "recordedAt": "2026-12-02T06:01:15"}, "recordedAt",
         "Send when the position was taken, with its time zone."),
        ({"position": [-1.29, 36.78], "recordedAt": "soon"}, "recordedAt",
         "Send when the position was taken, with its time zone."),
        ({"position": [-1.29, 36.78], "recordedAt": "2026-12-02T06:01:15Z", "accuracy": -3},
         "accuracy", "Send the accuracy in metres."),
        ({"position": [-1.29, 36.78], "recordedAt": "2026-12-02T06:01:15Z", "accuracy": "far"},
         "accuracy", "Send the accuracy in metres."),
    ],
)  # fmt: skip
def test_a_broken_position_is_refused(body, field, message):
    assert problems(PositionSchema, body) == {field: message}
