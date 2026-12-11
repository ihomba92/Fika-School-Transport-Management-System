"""What the driver's phone sends (Module 6, Part 1): a mark at a child's
stop, a mark at the boarding check, and a new phone number. Positions come
in Part 2."""

from marshmallow import ValidationError, fields, validate

from app.validation import KenyanPhone, StrictSchema

STOP_MARKS = ("picked-up", "dropped-off", "absent")
BOARDING_MARKS = ("boarded", "missing")


def _mark_field(choices, message):
    return fields.String(
        required=True,
        validate=validate.OneOf(choices, error=message),
        error_messages={"required": message, "null": message, "invalid": message},
    )


class StopMarkSchema(StrictSchema):
    """PUT /driver/trips/{tripId}/marks/{riderId}."""

    mark = _mark_field(STOP_MARKS, "Choose picked up, dropped off or absent.")


class BoardingMarkSchema(StrictSchema):
    """PUT /driver/trips/{tripId}/boarding/{riderId}."""

    mark = _mark_field(BOARDING_MARKS, "Choose boarded or missing.")


class DriverPhoneSchema(StrictSchema):
    """PATCH /driver/profile: the driver changes only their phone; the
    office keeps their name and licence."""

    phone = KenyanPhone(required=True)


# A pickup takes picked-up or absent; a drop-off takes dropped-off. Absent
# on a drop-off comes only from the day's attendance (the contract's
# NO_ABSENT_ON_DROPOFF, a 409, checked by the route).
MARKS_OF_KIND = {"morning": ("picked-up", "absent"), "evening": ("dropped-off", "absent")}
WRONG_MARK = {
    "morning": "This is a pickup: mark picked up or absent.",
    "evening": "This is a drop-off: mark dropped off.",
}


def check_mark_for_kind(kind, mark):
    """Refuses a mark the trip's kind never takes, as a field error."""
    if mark not in MARKS_OF_KIND[kind]:
        raise ValidationError({"mark": [WRONG_MARK[kind]]})
