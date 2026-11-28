"""Google sign-in: checking the ID token the front end gets from Google."""

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.errors import ApiError

INVALID = ApiError(401, "INVALID_GOOGLE_TOKEN", "We could not sign you in with Google. Try again.")


def verify_google_credential(credential):
    """Google's ID token → {"sub", "email", "name"}, checked with Google's keys.

    Tests replace this function; without GOOGLE_CLIENT_ID nobody can sign in
    with Google.
    """
    client_id = current_app.config["GOOGLE_CLIENT_ID"]
    if not client_id:
        raise INVALID
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        info = id_token.verify_oauth2_token(credential, google_requests.Request(), client_id)
    except ValueError:
        raise INVALID from None
    if not info.get("email_verified"):
        raise INVALID
    return {"sub": info["sub"], "email": info["email"].lower(), "name": info.get("name", "")}


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="google-signup")


def make_signup_token(google_user):
    """A signed note of who Google said this is, for completing the profile."""
    return _serializer().dumps(google_user)


def read_signup_token(token):
    max_age = current_app.config["GOOGLE_SIGNUP_LIFETIME"].total_seconds()
    try:
        return _serializer().loads(token, max_age=max_age)
    except (SignatureExpired, BadSignature):
        raise ApiError(
            401, "SIGNUP_EXPIRED", "This link has expired. Start again with Google."
        ) from None
