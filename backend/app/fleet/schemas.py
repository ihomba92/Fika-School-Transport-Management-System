"""Request bodies for the Fleet endpoints (api/openapi.yaml, Admin · Fleet).

The messages are the front end's (src/lib/validation/), so a field shows the
same sentence whether the browser or the server caught the problem.
"""

import datetime

from marshmallow import ValidationError, fields, post_load, validate, validates_schema

from app.fleet.buses import PLATE_PATTERN, tidy_plate
from app.models.fleet import GRADES, SEATS_MAX, SEATS_MIN, Run
from app.photos import clean_photo
from app.validation import Email, KenyanPhone, StrictSchema

CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"


def grade_field(data_key, message):
    return fields.String(
        required=True,
        data_key=data_key,
        validate=validate.OneOf(GRADES, error=message),
        error_messages={"required": message, "invalid": message},
    )


class TripTimeSchema(StrictSchema):
    """TripTimeForm: src/lib/validation/trip-time-schema.js, plus `run`.

    The front end's form has no `run` field: the dialog adds it, because a
    trip time is opened from the Pickups or the Drop-offs list.
    """

    name = fields.String(
        required=True,
        validate=[
            validate.Length(min=1, error="Give the trip time a name, such as Junior pickup"),
            validate.Length(max=40, error="Use at most 40 characters"),
        ],
        error_messages={"required": "Give the trip time a name, such as Junior pickup"},
    )
    run = fields.String(
        required=True,
        validate=validate.OneOf(["morning", "evening"], error="Choose pickup or drop-off"),
        error_messages={"required": "Choose pickup or drop-off"},
    )
    time = fields.String(
        required=True,
        validate=validate.Regexp(CLOCK, error="Enter a time, such as 06:00"),
        error_messages={"required": "Enter a time, such as 06:00"},
    )
    first_grade = grade_field("firstGrade", "Choose the first grade")
    last_grade = grade_field("lastGrade", "Choose the last grade")

    @validates_schema
    def grades_in_order(self, data, **kwargs):
        first, last = data.get("first_grade"), data.get("last_grade")
        if first and last and GRADES.index(first) > GRADES.index(last):
            raise ValidationError("The last grade must come after the first", "lastGrade")

    @post_load
    def to_table_values(self, data, **kwargs):
        """'06:00' → datetime.time(6, 0) and 'morning' → Run.MORNING, as the
        trip_times table stores them."""
        data["run"] = Run(data["run"])
        data["starts_at"] = datetime.time.fromisoformat(data.pop("time"))
        return data


# ── Buses and drivers ─────────────────────────────────────────────────────


class Plate(fields.String):
    """Tidied to "KDA 482K", then checked (src/lib/validation/bus-schemas.js)."""

    default_error_messages = {"required": "Enter the number plate"}

    def _deserialize(self, value, attr, data, **kwargs):
        text = super()._deserialize(value, attr, data, **kwargs).strip()
        if not text:
            raise ValidationError(self.error_messages["required"])
        plate = tidy_plate(text)
        if not PLATE_PATTERN.match(plate):
            raise ValidationError("Use the format KDA 482K")
        return plate


class Seats(fields.Field):
    """A whole number from 14 to 70. The front end sends a number; a string
    of digits is accepted too, as a form field would send it."""

    default_error_messages = {
        "required": "Enter the number of seats",
        "null": "Enter the number of seats",
    }

    def _deserialize(self, value, attr, data, **kwargs):
        text = str(value).strip() if value is not None and not isinstance(value, bool) else ""
        try:
            number = float(text)
        except ValueError:
            raise ValidationError(self.error_messages["required"]) from None
        if not number.is_integer():
            raise ValidationError("Use a whole number")
        if number < SEATS_MIN:
            raise ValidationError(f"A bus has at least {SEATS_MIN} seats")
        if number > SEATS_MAX:
            raise ValidationError(f"Check the seats: at most {SEATS_MAX}")
        return int(number)


class BusSchema(StrictSchema):
    """POST /admin/buses: the Add a bus form."""

    plate = Plate(required=True)
    seats = Seats(required=True)


class PhotoField(fields.Field):
    """An uploaded photo, checked and cleaned by app/photos.py (JPEG, PNG or
    WebP under 5 MB, resized, EXIF removed). Loads as the WebP bytes to store,
    so a bad photo is reported together with the other fields."""

    default_error_messages = {"required": "Add a recent photo", "null": "Add a recent photo"}

    def _deserialize(self, value, attr, data, **kwargs):
        try:
            return clean_photo(value)
        except ValidationError as error:
            raise ValidationError(error.messages["photo"]) from None


class DriverSchema(StrictSchema):
    """POST /admin/drivers: the Add a driver form (src/lib/validation/driver-schemas.js).

    Worded for the admin, who types someone else's details.
    """

    photo = PhotoField(required=True)
    full_name = fields.String(
        required=True,
        data_key="fullName",
        validate=[
            validate.Length(min=2, error="Enter the driver's full name"),
            validate.Length(max=100, error="Keep the name under 100 characters"),
        ],
        error_messages={"required": "Enter the driver's full name"},
    )
    email = Email(required=True, error_messages={"required": "Enter the driver's email address"})
    phone = KenyanPhone(
        required=True, error_messages={"required": "Enter the driver's phone number"}
    )
    licence = fields.String(
        required=True,
        validate=[
            validate.Length(min=5, error="Enter the driving licence number"),
            validate.Length(max=20, error="Check the licence number"),
        ],
        error_messages={"required": "Enter the driving licence number"},
    )

    @post_load
    def upper_case_licence(self, data, **kwargs):
        data["licence"] = data["licence"].upper()
        return data
