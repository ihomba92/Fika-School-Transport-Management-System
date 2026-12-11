"""Request bodies for children and applications. Messages are the front
end's (src/lib/validation/child-schema.js), so a field shows the same
sentence whether the browser or the server caught the problem."""

import json

from marshmallow import (
    ValidationError,
    fields,
    post_load,
    pre_load,
    validate,
    validates_schema,
)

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


# ── The Students page's query (Part 3) ────────────────────────────────────

ALL = "all"
PER_PAGE = 50
PER_PAGE_MAX = 200


class StudentFiltersSchema(StrictSchema):
    """GET /admin/students?search=&grade=&plan=&route=&fees=&page=&perPage=.
    An empty value means "all", as when the screen clears a filter. The
    route is any text: a route removed since the link was copied finds no
    one rather than breaking the page. Students are listed by route, not
    by bus: the bus is the Schedule's (asked for on 10 Dec 2026)."""

    search = fields.String(
        load_default="",
        validate=validate.Length(max=100, error="Keep the search to 100 characters or fewer."),
    )
    grade = fields.String(
        load_default=ALL,
        validate=validate.OneOf([ALL, *GRADES], error="Choose a grade from the list."),
    )
    plan = fields.String(
        load_default=ALL,
        validate=validate.OneOf(
            [ALL, *(p.value for p in Plan)], error="Choose a plan from the list."
        ),
    )
    route = fields.String(load_default=ALL, validate=validate.Length(max=40))
    fees = fields.String(
        load_default=ALL,
        validate=validate.OneOf(
            [ALL, "paid", "upcoming", "overdue"], error="Choose a fees status from the list."
        ),
    )
    page = fields.Integer(
        load_default=1,
        strict=False,
        validate=validate.Range(min=1, error="Choose a page from 1 up."),
        error_messages={"invalid": "Choose a page from 1 up."},
    )
    perPage = fields.Integer(  # noqa: N815 (the contract's name)
        load_default=PER_PAGE,
        validate=validate.Range(
            min=1, max=PER_PAGE_MAX, error="Show between 1 and 200 students a page."
        ),
        error_messages={"invalid": "Show between 1 and 200 students a page."},
    )

    @pre_load
    def drop_empty(self, data, **kwargs):
        """`grade=` is the same as leaving it out."""
        return {k: v for k, v in data.items() if not (isinstance(v, str) and v.strip() == "")}


# ── Putting a student on a route (Part 4) ─────────────────────────────────

RUN_WORDS = {"morning": "pickup", "evening": "drop-off"}


class RunChoiceField(fields.Field):
    """One run of the assignment: `{routeId}` or null; an empty routeId is
    none. Anything else in it, such as a `busId` from an older screen, is
    ignored: the Schedule decides the bus (decided 7 Dec 2026)."""

    default_error_messages = {"invalid": "Choose a route from the list, or none."}

    def _deserialize(self, value, attr, data, **kwargs):
        if value is None:
            return None
        if not isinstance(value, dict):
            raise self.make_error("invalid")
        route_id = value.get("routeId")
        if route_id is None:
            return None
        if not isinstance(route_id, str) or len(route_id.strip()) > 40:
            raise self.make_error("invalid")
        return route_id.strip() or None


class AssignmentSchema(StrictSchema):
    """PUT /admin/students/{id}/assignment: a route id (or None) per run."""

    morning = RunChoiceField(
        required=True,
        allow_none=True,
        error_messages={"required": "Choose a pickup route, or none."},
    )
    evening = RunChoiceField(
        required=True,
        allow_none=True,
        error_messages={"required": "Choose a drop-off route, or none."},
    )


def check_runs(plan, choice):
    """Each run of the plan needs a route; a run outside it is ignored and
    comes back as None. Raises ValidationError naming the empty run."""
    runs = Plan(plan).runs
    missing = {
        run: f"Choose a route for the {RUN_WORDS[run]}."
        for run in ("morning", "evening")
        if run in runs and not choice[run]
    }
    if missing:
        raise ValidationError(missing)
    return {run: choice[run] if run in runs else None for run in ("morning", "evening")}


# ── Waiting for a route (Modules 4 and 5, Part 3) ─────────────────────────

MAX_GROUP = 200
ID_LENGTH = 40
GROUP_ID_LENGTH = 2000


def _student_ids(value):
    if not value:
        raise ValidationError("Choose at least one student.")
    if len(value) > MAX_GROUP:
        raise ValidationError(f"Place {MAX_GROUP} students or fewer at a time.")
    if len(set(value)) != len(value):
        raise ValidationError("Each student can be placed once.")


class ApproveGroupSchema(StrictSchema):
    """POST /admin/placements/approve: a whole group onto one route. The
    route decides the bus and each child's own pins their stops (decided 7
    Dec 2026): a busId or stopId from an older screen is ignored."""

    studentIds = fields.List(
        fields.String(
            validate=validate.Length(min=1, max=ID_LENGTH),
            error_messages={"invalid": "Choose students from the list."},
        ),
        required=True,
        validate=_student_ids,
        error_messages={
            "required": "Choose at least one student.",
            "null": "Choose at least one student.",
            "invalid": "Choose students from the list.",
        },
    )
    routeId = fields.String(
        required=True,
        validate=validate.Length(min=1, max=ID_LENGTH, error="Choose a route from the list."),
        error_messages={
            "required": "Choose a route.",
            "null": "Choose a route.",
            "invalid": "Choose a route from the list.",
        },
    )


def group_id_ok(group_id):
    """A dismissed group's id from the path: student ids joined with "+",
    short enough to store. Anything else is no group the page showed."""
    if not group_id or len(group_id) > GROUP_ID_LENGTH:
        return False
    parts = group_id.split("+")
    return all(0 < len(p) <= ID_LENGTH for p in parts) and parts == sorted(set(parts))
