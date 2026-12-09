"""Settings, read from the environment (.env in development).

`FIKA_ENV` picks one of the classes below. Secrets never live in this file.
"""

import os
import re
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


def _phone(name, default):
    """A Kenyan phone in +254 form; a mistyped one stops the app at start."""
    value = (os.environ.get(name) or default).replace(" ", "")
    if value.startswith("0"):
        value = "+254" + value[1:]
    if not re.fullmatch(r"\+254[17]\d{8}", value):
        raise RuntimeError(f"{name} must be a Kenyan phone, like +254709112200 or 0709 112200.")
    return value


def _position(name, default):
    """'-1.2805, 36.769' → [-1.2805, 36.769]."""
    value = os.environ.get(name)
    if not value:
        return default
    latitude, longitude = (float(part) for part in value.split(","))
    return [latitude, longitude]


def _flag(name, default):
    value = os.environ.get(name)
    return default if value is None else value.lower() in {"1", "true", "yes"}


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Access tokens (api/decisions/0001-sign-in-tokens.md): JWTs in the
    # Authorization header, 15 minutes. Refresh tokens are not JWTs: they are
    # random strings in an HttpOnly cookie, stored hashed (app/auth/sessions.py).
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY")
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
    REFRESH_TOKEN_LIFETIME = timedelta(days=30)
    # A rotated refresh token still works this long (two tabs opening at once).
    REFRESH_TOKEN_GRACE = timedelta(seconds=30)
    REFRESH_COOKIE_NAME = "fika_refresh"
    REFRESH_COOKIE_PATH = "/api/v1/auth"
    REFRESH_COOKIE_SECURE = True

    EMAIL_VERIFY_LIFETIME = timedelta(hours=24)
    PASSWORD_RESET_LIFETIME = timedelta(hours=1)
    # A new driver's "set your password" link (Module 3, decided 1 Dec 2026).
    DRIVER_SETUP_LIFETIME = timedelta(hours=72)
    GOOGLE_SIGNUP_LIFETIME = timedelta(minutes=30)

    FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
    # Where browsers reach the API, for links in emails. In development Vite
    # passes /api on to Flask, so it is the front end's address + /api/v1.
    PUBLIC_API_URL = os.environ.get("PUBLIC_API_URL") or f"{FRONTEND_URL}/api/v1"
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID") or None

    # The version of the Terms and Privacy notice people agree to when they
    # sign up (LEGAL_UPDATED in the front end's src/config/legal.js).
    LEGAL_VERSION = "2026-11-27"

    # Turning a map pin into a street name (FR-2.2). OpenStreetMap's free
    # Nominatim service asks every app to name itself and to send at most one
    # request a second; app/places.py keeps to both.
    GEOCODER_URL = os.environ.get("GEOCODER_URL") or "https://nominatim.openstreetmap.org/reverse"
    GEOCODER_USER_AGENT = (
        os.environ.get("GEOCODER_USER_AGENT") or "Fika school transport (fika.school)"
    )
    # The road between stops (Module 5): an OSRM server. The public demo is
    # best-effort and for light use; Fika asks it only when a route's stops
    # change (app/routing.py). Point this at your own or a paid OSRM server
    # when Fika goes live. Empty ROUTER_URL turns the router off: straight
    # lines and estimated times.
    ROUTER_URL = os.environ.get("ROUTER_URL", "https://router.project-osrm.org")

    # The school: every route ends here (Module 3, decided 1 Dec 2026). One
    # install serves one school. Defaults are the front end's sample school.
    SCHOOL_NAME = os.environ.get("SCHOOL_NAME") or "Greenfield Academy"
    SCHOOL_POSITION = _position("SCHOOL_POSITION", [-1.2805, 36.769])
    SCHOOL_DROP_OFF_NOTE = os.environ.get("SCHOOL_DROP_OFF_NOTE") or "Drop-off at main gate"
    # The transport office's phone, shown on a student's page and to drivers.
    OFFICE_PHONE = _phone("OFFICE_PHONE", "+254709112200")

    # Too many sign-in attempts from one place get 429 (app/extensions.py).
    RATELIMIT_ENABLED = _flag("RATELIMIT_ENABLED", True)
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Uploaded photos: a folder for now (app/storage.py). Requests larger than
    # this are refused before Flask reads them (a photo may be 5 MB).
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or None
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024

    # Logs (app/logs.py): "json" in production, "console" while developing.
    LOG_FORMAT = os.environ.get("LOG_FORMAT", "json")
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    # Where emails go: "console" prints them in the terminal (development);
    # "memory" keeps them for tests. A real provider (Brevo) comes later.
    MAIL_BACKEND = "console"


class DevelopmentConfig(Config):
    LOG_FORMAT = os.environ.get("LOG_FORMAT", "console")
    # http://localhost has no HTTPS, so the cookie can't be Secure there.
    REFRESH_COOKIE_SECURE = False
    # The end-to-end tests log in dozens of times a minute.
    RATELIMIT_ENABLED = _flag("RATELIMIT_ENABLED", False)


class TestingConfig(Config):
    TESTING = True
    # Tests never call the real router: straight lines and estimated times,
    # unless a test stands in for it (tests/test_routing.py).
    ROUTER_URL = ""
    LOG_FORMAT = "console"
    LOG_LEVEL = "WARNING"
    SECRET_KEY = "test-secret"
    JWT_SECRET_KEY = "test-jwt-secret-that-is-long-enough-for-hs256"
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://fika:fika@localhost:5432/fika_test"
    )
    REFRESH_COOKIE_SECURE = False
    # On, so the limits are tested; the counts start again for each test.
    RATELIMIT_ENABLED = True
    MAIL_BACKEND = "memory"


class ProductionConfig(Config):
    pass


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
