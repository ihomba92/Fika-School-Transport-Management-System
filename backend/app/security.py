"""Who may call what.

Every endpoint except the public sign-in ones needs `Authorization: Bearer
<access token>`; each role has its own path prefix and decorator:

    @bp.get("/parent/family")
    @role_required(Role.PARENT)
    def family(): ...
"""

import uuid
from functools import wraps

from flask import request
from flask_jwt_extended import current_user, verify_jwt_in_request

from app.errors import ApiError, error_response
from app.extensions import db, jwt
from app.logs import identify
from app.models import User


@jwt.user_lookup_loader
def load_user(_header, claims):
    user = db.session.get(User, _uuid(claims["sub"]))
    return user if user and user.is_active else None


def _uuid(value):
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError):
        return None


# The front end refreshes the token once when it sees TOKEN_EXPIRED; every
# other 401 sends the person to the log in page.
@jwt.expired_token_loader
def expired(_header, _claims):
    return error_response(401, "TOKEN_EXPIRED", "Your session has expired.")


@jwt.unauthorized_loader
def missing(_reason):
    return error_response(401, "UNAUTHENTICATED", "Log in to continue.")


@jwt.invalid_token_loader
def invalid(_reason):
    return error_response(401, "UNAUTHENTICATED", "Log in to continue.")


@jwt.user_lookup_error_loader
def unknown_user(_header, _claims):
    return error_response(401, "UNAUTHENTICATED", "Log in to continue.")


def role_required(*roles):
    """Signed in, with one of `roles` (any role when none is given)."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            identify(current_user)
            if roles and current_user.role not in roles:
                raise ApiError(403, "WRONG_ROLE", "This page is for another kind of account.")
            return view(*args, **kwargs)

        return wrapper

    return decorator


def client_header_required(view):
    """For the two requests that use the refresh cookie (CSRF protection).

    A page on another site can't add a custom header unless CORS allows it,
    and CORS only allows Fika's own address.
    """

    @wraps(view)
    def wrapper(*args, **kwargs):
        if request.headers.get("X-Fika-Client") != "web":
            raise ApiError(403, "MISSING_CLIENT_HEADER", "Missing X-Fika-Client header.")
        return view(*args, **kwargs)

    return wrapper
