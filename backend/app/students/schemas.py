"""Request bodies for children and applications. Messages are the front
end's (src/lib/validation/child-schema.js), so a field shows the same
sentence whether the browser or the server caught the problem."""

import json

from marshmallow import ValidationError, fields, post_load, validate, validates_schema

from app.fleet.schemas import PhotoField
from app.models.fleet import GRADES
from app.models.students import Plan
from app.students.rules import places_needed
from app.validation import StrictSchema

ADDRESS_MESSAGE = "Type the street, estate or building"
PIN_MESSAGE = "Place the pin on the map"


class PlacePart(fields.Field):
    """A pickup or drop-off, sent as a JSON part of the multipart form (or as
    an object in JSON). Loads as the dict sent, or None; the schema checks it
    against the plan, so a place the plan doesn't need is never an error."""

    def _deserialize(self, value, attr, data, **kwargs):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return None
        return value if isinstance(value, dict) else None


def _clean_place(sent, prefix, errors):
    """{address, landmark, position} from what was sent, adding any problems
    to `errors` at paths such as "pickup.address"."""
    sent = sent or {}
    address = sent.get("address")
    address = address.strip() if isinstance(address, str) else ""
    landmark = sent.get("landmark")
    landmark = landmark.strip() if isinstance(landmark, str) else ""
    position = sent.get("position")

    if len(address) < 3:
        errors[f"{prefix}.address"] = [ADDRESS_MESSAGE]
    elif len(address) > 200:
        errors[f"{prefix}.address"] = ["Keep the address under 200 characters"]
    if len(landmark) > 200:
        errors[f"{prefix}.landmark"] = ["Keep directions under 200 characters"]
    try:
        latitude, longitude = (float(n) for n in position)
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError
    except (TypeError, ValueError):
        errors[f"{prefix}.position"] = [PIN_MESSAGE]
        latitude = longitude = None
    return {
        "address": address,
        "landmark": landmark or None,
        "position": [latitude, longitude],
    }


class ChildSchema(StrictSchema):
    """PUT /parent/children/{id}: the Edit child form. Leaving out the photo
    keeps the saved one."""

    photo = PhotoField(load_default=None)
    full_name = fields.String(
        required=True,
        data_key="fullName",
        validate=[
            validate.Length(min=2, error="Enter your child's full name"),
            validate.Length(max=100, error="Keep the name under 100 characters"),
        ],
        error_messages={"required": "Enter your child's full name"},
    )
    grade = fields.String(
        required=True,
        validate=validate.OneOf(GRADES, error="Choose a grade"),
        error_messages={"required": "Choose a grade", "null": "Choose a grade"},
    )
    plan = fields.String(
        required=True,
        validate=validate.OneOf([p.value for p in Plan], error="Choose a transport plan"),
        error_messages={"required": "Choose a transport plan", "null": "Choose a transport plan"},
    )
    pickup = PlacePart(load_default=None, allow_none=True)
    dropoff = PlacePart(load_default=None, allow_none=True)

    # Runs even when the name is missing, on what was sent, so the parent sees
    # every problem after one tap on Save (as the front end does).
    @validates_schema(skip_on_field_errors=False, pass_original=True)
    def places_for_the_plan(self, data, original, **kwargs):
        plan = original.get("plan") if isinstance(original, dict) else None
        if plan not in [p.value for p in Plan]:
            return
        errors = {}
        for kind in places_needed(plan):
            _clean_place(data.get(kind.value), kind.value, errors)
        if errors:
            raise ValidationError(errors)

    @post_load
    def to_values(self, data, **kwargs):
        """Plan as a Plan, and `places` holding only those the plan needs:
        {PlaceKind.PICKUP: {address, landmark, position}, …}."""
        plan = Plan(data["plan"])
        data["plan"] = plan
        data["places"] = {
            kind: _clean_place(data.get(kind.value), kind.value, {}) for kind in places_needed(plan)
        }
        data.pop("pickup", None)
        data.pop("dropoff", None)
        return data


class NewChildSchema(ChildSchema):
    """POST /parent/children: the Add a child form. A recent photo is
    required, so the driver can recognise the child (FR-2.1)."""

    photo = PhotoField(required=True)


class DeclineSchema(StrictSchema):
    """POST /admin/applications/{id}/decline: the reason the parent sees."""

    reason = fields.String(
        required=True,
        validate=[
            validate.Length(min=1, error="Give the parent a reason."),
            validate.Length(max=500, error="Keep the reason to 500 characters or fewer."),
        ],
        error_messages={
            "required": "Give the parent a reason.",
            "null": "Give the parent a reason.",
            "invalid": "Give the parent a reason.",
        },
    )
