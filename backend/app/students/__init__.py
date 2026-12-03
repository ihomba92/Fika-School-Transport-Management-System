"""Parents' children and the office's applications and students
(api/openapi.yaml, Parent and Admin · Today)."""

from flask import Blueprint

bp = Blueprint("students", __name__, url_prefix="/api/v1")

from app.students import routes  # noqa: E402, F401  (registers the routes on bp)
