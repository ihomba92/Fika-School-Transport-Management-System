"""Request bodies for the Fleet endpoints (api/openapi.yaml, Admin · Fleet).

The messages are the front end's (src/lib/validation/), so a field shows the
same sentence whether the browser or the server caught the problem.
"""

import datetime
import re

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


# ── Routes ────────────────────────────────────────────────────────────────


def clock_field(**kwargs):
    """A time such as 06:45 (route-schema.js: "Use a time like 06:45")."""
    message = "Use a time like 06:45"
    return fields.String(
        required=True,
        validate=validate.Regexp(CLOCK, error=message),
        error_messages={"required": message, "null": message},
        **kwargs,
    )


class Position(fields.Field):
    """[latitude, longitude] on the map. Missing or out of range is the same
    problem to the admin: the stop isn't on the map."""

    default_error_messages = {
        "required": "Place the stop on the map",
        "null": "Place the stop on the map",
    }

    def _deserialize(self, value, attr, data, **kwargs):
        try:
            latitude, longitude = (float(n) for n in value)
        except (TypeError, ValueError):
            raise ValidationError(self.error_messages["required"]) from None
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValidationError(self.error_messages["required"])
        return [latitude, longitude]


class StopFormSchema(StrictSchema):
    """One stop in the route form. `id` is left out for a new stop."""

    id = fields.String(load_default=None)
    name = fields.String(
        required=True,
        validate=[
            validate.Length(min=2, error="Name the stop, for example the street"),
            validate.Length(max=60, error="Keep the name under 60 characters"),
        ],
        error_messages={"required": "Name the stop, for example the street"},
    )
    landmark = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.Length(max=120, error="Keep the note under 120 characters"),
    )
    time = clock_field()
    position = Position(required=True)
    # Which stretch of a split route the stop is on (decided 7 Dec 2026).
    # Left out, a kept stop keeps its stretch and a new one joins stretch 1.
    stretch = fields.Integer(
        load_default=None,
        allow_none=True,
        strict=True,
        validate=validate.Range(min=1, max=9, error="Choose a stretch from 1 to 9"),
        error_messages={"invalid": "Choose a stretch from 1 to 9"},
    )

    @post_load
    def empty_is_none(self, data, **kwargs):
        data["id"] = data.get("id") or None
        data["landmark"] = data.get("landmark") or None
        return data


class RouteSchema(StrictSchema):
    """RouteForm (src/lib/validation/route-schema.js, FR-3.10). The school
    isn't sent: the server adds it as the last stop."""

    name = fields.String(
        required=True,
        validate=[
            validate.Length(min=2, error='Name the route, for example "Kilimani route"'),
            validate.Length(max=60, error="Keep the name under 60 characters"),
        ],
        error_messages={"required": 'Name the route, for example "Kilimani route"'},
    )
    stops = fields.List(
        fields.Nested(StopFormSchema),
        required=True,
        validate=validate.Length(min=1, error="Add at least one stop"),
        error_messages={"required": "Add at least one stop"},
    )
    school_time = clock_field(data_key="schoolTime")

    # Runs even when other fields failed, on what was sent, so the admin sees
    # every problem after one tap on Save (as the front end does).
    @validates_schema(skip_on_field_errors=False, pass_original=True)
    def times_in_order(self, data, original, **kwargs):
        """The bus reaches each stop after the one before, and the school last."""
        stops = original.get("stops") if isinstance(original, dict) else None
        if not isinstance(stops, list) or not stops:
            return
        times = [s.get("time") if isinstance(s, dict) else None for s in stops]
        times.append(original.get("schoolTime"))
        errors = {}
        for index in range(1, len(times)):
            value, before = times[index], times[index - 1]
            if not (_is_clock(value) and _is_clock(before)) or value > before:
                continue
            message = f"Make this later than {before}"
            if index == len(times) - 1:
                errors["schoolTime"] = [message]
            else:
                errors.setdefault("stops", {})[index] = {"time": [message]}
        if errors:
            raise ValidationError(errors)

    @validates_schema(skip_on_field_errors=False, pass_original=True)
    def stretches_in_order(self, data, original, **kwargs):
        """Stretches run along the route: 1 from the first stop, then 2, and
        so on, never back, never skipping one."""
        stops = original.get("stops") if isinstance(original, dict) else None
        if not isinstance(stops, list):
            return
        expected = 1
        for index, stop in enumerate(stops):
            stretch = stop.get("stretch") if isinstance(stop, dict) else None
            if not isinstance(stretch, int) or isinstance(stretch, bool):
                continue
            if stretch not in (expected, expected + 1) or (index == 0 and stretch != 1):
                raise ValidationError(
                    {"stops": {index: {"stretch": [STRETCH_ORDER.format(n=expected)]}}}
                )
            expected = stretch

    @post_load
    def to_table_values(self, data, **kwargs):
        """Times as datetime.time, as the tables store them."""
        data["school_time"] = datetime.time.fromisoformat(data["school_time"])
        for stop in data["stops"]:
            stop["arrives_at"] = datetime.time.fromisoformat(stop.pop("time"))
        return data


STRETCH_ORDER = "Stretches run along the route: keep this on stretch {n} or the next one"


def _is_clock(value):
    return isinstance(value, str) and re.match(CLOCK, value) is not None


# ── Shifts ────────────────────────────────────────────────────────────────


def optional_id(data_key):
    """A driver or route id, or null for none. The screen sends null; an
    empty string means the same."""
    return fields.String(data_key=data_key, load_default=None, allow_none=True)


class ShiftRowSchema(StrictSchema):
    """One bus in a shift: who drives it and which route it runs."""

    bus_id = fields.String(
        required=True,
        data_key="busId",
        validate=validate.Length(min=1, error="Choose a bus"),
        error_messages={"required": "Choose a bus", "null": "Choose a bus"},
    )
    driver_id = optional_id("driverId")
    route_id = optional_id("routeId")
    # The stretch of the route this bus runs; 1 for a route not split.
    stretch = fields.Integer(
        load_default=1,
        strict=True,
        validate=validate.Range(min=1, max=9, error="Choose a stretch from the list"),
        error_messages={
            "invalid": "Choose a stretch from the list",
            "null": "Choose a stretch from the list",
        },
    )

    @post_load
    def empty_is_none(self, data, **kwargs):
        data["driver_id"] = data.get("driver_id") or None
        data["route_id"] = data.get("route_id") or None
        return data


class ShiftSchema(StrictSchema):
    """PUT /admin/schedule/{date}/{tripId}: every bus's row in one shift.
    The screen has no form for it, only dropdowns, so these messages are the
    server's own. An empty list clears the shift."""

    rows = fields.List(
        fields.Nested(ShiftRowSchema),
        required=True,
        error_messages={"required": "Send the shift's rows", "null": "Send the shift's rows"},
    )

    @validates_schema
    def one_row_per_bus(self, data, **kwargs):
        seen = set()
        errors = {}
        for index, row in enumerate(data.get("rows", [])):
            if row["bus_id"] in seen:
                errors[index] = {"busId": ["Each bus can be in a shift only once"]}
            seen.add(row["bus_id"])
        if errors:
            raise ValidationError({"rows": errors})
