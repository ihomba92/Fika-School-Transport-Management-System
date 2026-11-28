"""Sign-up, sign-in, sessions and passwords (api/openapi.yaml, Auth)."""

from flask import Blueprint

bp = Blueprint("auth", __name__, url_prefix="/api/v1")

from app.auth import routes  # noqa: E402, F401  (registers the routes on bp)
