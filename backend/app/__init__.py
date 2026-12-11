"""The Fika API: a Flask app that answers api/openapi.yaml."""

import os
from pathlib import Path

from flask import Flask, abort, request

from app.config import CONFIGS
from app.errors import register_error_handlers
from app.extensions import cors, db, jwt, limiter, migrate
from app.logs import configure_logging


def create_app(env=None):
    env = env or os.environ.get("FIKA_ENV", "development")
    app = Flask(__name__)
    app.config.from_object(CONFIGS[env])
    _check_settings(app)
    # JSON keys in the order the code writes them, as in the contract.
    app.json.sort_keys = False
    app.config["UPLOAD_FOLDER"] = app.config["UPLOAD_FOLDER"] or str(
        Path(app.instance_path) / "uploads"
    )
    configure_logging(app)

    @app.before_request
    def refuse_huge_bodies():
        # Before anything reads the body, whatever kind of body it is.
        limit = app.config["MAX_CONTENT_LENGTH"]
        if request.content_length and request.content_length > limit:
            abort(413)

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    limiter.init_app(app)
    # Only the front end's own address may call the API from a browser, with
    # the refresh cookie (supports_credentials).
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": [app.config["FRONTEND_URL"]]}},
        supports_credentials=True,
        allow_headers=["Authorization", "Content-Type", "Accept-Language", "X-Fika-Client"],
    )

    from app import models, security  # noqa: F401  (tables and JWT callbacks)
    from app.auth import bp as auth_bp
    from app.files import bp as files_bp
    from app.fleet import bp as fleet_bp
    from app.payments.settings import bp as fee_settings_bp
    from app.places_routes import bp as places_bp
    from app.students import bp as students_bp
    from app.trips import family  # noqa: F401  (the parent's routes, on the same blueprint)
    from app.trips.office import bp as trips_bp  # driver.py's routes too

    app.register_blueprint(auth_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(fleet_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(places_bp)
    app.register_blueprint(trips_bp)
    app.register_blueprint(fee_settings_bp)
    register_error_handlers(app)

    from app.cli import register_commands

    register_commands(app)
    return app


def _check_settings(app):
    missing = [
        name
        for name in ("SECRET_KEY", "JWT_SECRET_KEY", "SQLALCHEMY_DATABASE_URI")
        if not app.config.get(name)
    ]
    if missing:
        raise RuntimeError(
            f"Missing settings: {', '.join(missing)}. Copy .env.example to .env and fill it in."
        )
    weak = "change-me" in app.config["SECRET_KEY"] + app.config["JWT_SECRET_KEY"]
    if weak and os.environ.get("FIKA_ENV") == "production":
        raise RuntimeError("Set real SECRET_KEY and JWT_SECRET_KEY values before going live.")
