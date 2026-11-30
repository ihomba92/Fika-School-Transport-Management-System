"""Request bodies for the Fleet endpoints (api/openapi.yaml, Admin · Fleet).

The messages are the front end's (src/lib/validation/), so a field shows the
same sentence whether the browser or the server caught the problem.
"""

import datetime

from marshmallow import ValidationError, fields, post_load, validate, validates_schema

from app.models.fleet import GRADES, Run
from app.validation import StrictSchema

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
