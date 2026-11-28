"""Refresh tokens: starting, renewing and ending a signed-in session.

See api/decisions/0001-sign-in-tokens.md. The raw token only ever exists in
the cookie; the database keeps its SHA-256 hash.
"""

import hashlib
import secrets
import uuid

from flask import current_app
from flask_jwt_extended import create_access_token

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.logs import log
from app.models import RefreshToken


def hash_token(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def access_token_for(user):
    return create_access_token(identity=str(user.id), additional_claims={"role": user.role.value})


def _issue(user, family_id):
    raw = secrets.token_urlsafe(32)
    db.session.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id,
            token_hash=hash_token(raw),
            expires_at=now() + current_app.config["REFRESH_TOKEN_LIFETIME"],
        )
    )
    return raw


def start_session(user):
    """After logging in: a new family of refresh tokens for this device."""
    return _issue(user, uuid.uuid4())


def _ended():
    return ApiError(401, "UNAUTHENTICATED", "Log in to continue.")


def renew_session(raw):
    """Swaps a refresh token for a new one. Returns (user, new raw token).

    A token that was already swapped still works for a short grace period
    (two tabs opening at once). After that, seeing it again means it was
    copied, so every token in its family is revoked: whoever has it, and the
    real person, must log in again.
    """
    token = db.session.scalar(
        db.select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw or ""))
    )
    moment = now()
    if token is None or token.revoked_at is not None or token.expires_at <= moment:
        raise _ended()

    if token.rotated_at is not None:
        if moment - token.rotated_at > current_app.config["REFRESH_TOKEN_GRACE"]:
            # Worth an alert in production: someone may have copied a cookie.
            log.warning(
                "session.reuse_detected", user_id=str(token.user_id), family=str(token.family_id)
            )
            revoke_family(token.family_id)
            db.session.commit()
            raise _ended()
    else:
        token.rotated_at = moment

    user = token.user
    if not user.is_active:
        raise _ended()
    new_raw = _issue(user, token.family_id)
    return user, new_raw


def revoke_family(family_id):
    db.session.execute(
        db.update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now())
    )


def end_session(raw):
    """Logging out on this device. Unknown tokens are ignored."""
    token = db.session.scalar(
        db.select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw or ""))
    )
    if token is not None:
        revoke_family(token.family_id)


def end_all_sessions(user):
    """After a password reset: every device signs in again."""
    db.session.execute(
        db.update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now())
    )


def set_refresh_cookie(response, raw):
    config = current_app.config
    response.set_cookie(
        config["REFRESH_COOKIE_NAME"],
        raw,
        max_age=int(config["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=config["REFRESH_COOKIE_PATH"],
        secure=config["REFRESH_COOKIE_SECURE"],
        httponly=True,
        samesite="Strict",
    )
    return response


def clear_refresh_cookie(response):
    config = current_app.config
    response.delete_cookie(
        config["REFRESH_COOKIE_NAME"],
        path=config["REFRESH_COOKIE_PATH"],
        secure=config["REFRESH_COOKIE_SECURE"],
        httponly=True,
        samesite="Strict",
    )
    return response
