"""What the driver's phone sends (Module 6): a mark at a child's stop, a
mark at the boarding check, a new phone number (Part 1), and the bus's
position (Part 2)."""

from marshmallow import ValidationError, fields, validate

from app.fleet.schemas import Position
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


# ── Positions (Part 2) ────────────────────────────────────────────────────

MAX_ACCURACY = 100_000  # metres: anything beyond is a broken reading


class GpsPosition(Position):
    """[latitude, longitude] from the phone: on the globe, or refused."""

    default_error_messages = {
        "required": "Send the position as [latitude, longitude].",
        "null": "Send the position as [latitude, longitude].",
    }


class PositionSchema(StrictSchema):
    """POST /driver/positions. Whether a good position is kept (a trip
    running, 5 s apart, within the clock window) is live.keep_position's
    call, not a refusal: the phone never stops for it."""

    position = GpsPosition(required=True)
    accuracy = fields.Float(
        load_default=None,
        allow_none=True,
        allow_nan=False,
        validate=validate.Range(min=0, max=MAX_ACCURACY, error="Send the accuracy in metres."),
        error_messages={"invalid": "Send the accuracy in metres."},
    )
    # Only a time with its zone: a phone's local time without one could be
    # read three hours out.
    recordedAt = fields.AwareDateTime(
        required=True,
        error_messages={
            "required": "Send when the position was taken.",
            "null": "Send when the position was taken.",
            "invalid": "Send when the position was taken, with its time zone.",
            "invalid_awareness": "Send when the position was taken, with its time zone.",
        },
    )
