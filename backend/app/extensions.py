"""The Flask extensions, created once and attached in create_app()."""

from flask import request
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
migrate = Migrate()
jwt = JWTManager()
cors = CORS()
limiter = Limiter(key_func=get_remote_address)


def email_and_address():
    """Rate-limit key for logging in: the same email from the same address."""
    body = request.get_json(silent=True) or {}
    email = str(body.get("email", "")).strip().lower()
    return f"{get_remote_address()}:{email}"
