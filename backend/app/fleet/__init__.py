"""Trip times, buses, drivers, routes and the schedule (api/openapi.yaml, Admin · Fleet)."""

from flask import Blueprint

bp = Blueprint("fleet", __name__, url_prefix="/api/v1/admin")

from app.fleet import routes  # noqa: E402, F401  (registers the routes on bp)
