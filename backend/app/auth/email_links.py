"""One-time links sent by email: confirming an address, resetting a password,
and a new driver's first password."""

import secrets

from flask import current_app

from app.auth.sessions import hash_token
from app.clock import now
from app.extensions import db
from app.mail import send_email
from app.models.tokens import EmailPurpose, EmailToken


def _new_token(user, purpose, lifetime):
    raw = secrets.token_urlsafe(32)
    db.session.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            expires_at=now() + lifetime,
        )
    )
    return raw


def use_token(raw, purpose):
    """The link's token, marked used; None when it is wrong, used or expired."""
    token = db.session.scalar(
        db.select(EmailToken).where(
            EmailToken.token_hash == hash_token(raw or ""), EmailToken.purpose == purpose
        )
    )
    if token is None or token.used_at is not None or token.expires_at <= now():
        return None
    token.used_at = now()
    return token


def send_verification_email(user):
    raw = _new_token(user, EmailPurpose.VERIFY, current_app.config["EMAIL_VERIFY_LIFETIME"])
    # The link goes to the API, which confirms the address and then sends the
    # browser on to the front end's log in page.
    link = f"{current_app.config['PUBLIC_API_URL']}/auth/verify-email?token={raw}"
    send_email(
        user.email,
        "Confirm your email for Fika",
        f"Hello {user.name},\n\n"
        f"Confirm your email address to start using Fika:\n{link}\n\n"
        "The link works for 24 hours. If you didn't sign up, ignore this email.",
    )


def send_password_reset_email(user):
    raw = _new_token(user, EmailPurpose.RESET, current_app.config["PASSWORD_RESET_LIFETIME"])
    link = f"{current_app.config['FRONTEND_URL']}/reset-password?token={raw}"
    send_email(
        user.email,
        "Reset your Fika password",
        f"Hello {user.name},\n\n"
        f"Choose a new password here:\n{link}\n\n"
        "The link works once, for 1 hour. If you didn't ask for it, ignore this "
        "email: your password stays the same.",
    )


def send_driver_welcome_email(user):
    """A new driver chooses their first password through the reset page.

    No password travels by email; the driver still picks their own, as
    FR-1.2 intends. The link lasts 72 hours, and opening it confirms the
    address. If it expires, the driver uses "Forgot password?".
    """
    raw = _new_token(user, EmailPurpose.RESET, current_app.config["DRIVER_SETUP_LIFETIME"])
    link = f"{current_app.config['FRONTEND_URL']}/reset-password?token={raw}"
    send_email(
        user.email,
        "Your Fika driver account",
        f"Hello {user.name},\n\n"
        "The school's transport office has made you a Fika driver account. "
        f"Choose your password here:\n{link}\n\n"
        'The link works once, for 3 days. After that, use "Forgot password?" '
        "on the log in page.",
    )
