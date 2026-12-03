"""GET /api/v1/places/address: a street name for a map pin."""

from flask import Blueprint, request

from app.errors import ApiError
from app.extensions import limiter
from app.places import address_at
from app.security import role_required

bp = Blueprint("places", __name__, url_prefix="/api/v1/places")


def _number(name, low, high):
    try:
        value = float(request.args.get(name, ""))
    except ValueError:
        value = None
    if value is None or not low <= value <= high:
        raise ApiError(
            422, "VALIDATION", "Place the pin on the map", {name: "Place the pin on the map"}
        )
    return value


@bp.get("/address")
@role_required()
@limiter.limit("30 per minute")
def address():
    """Any signed-in user: parents for their children, the office for stops."""
    latitude = _number("lat", -90, 90)
    longitude = _number("lng", -180, 180)
    found = address_at(latitude, longitude)
    if found is None:
        return "", 204
    return {"address": found}
