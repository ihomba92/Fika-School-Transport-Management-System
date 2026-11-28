"""The Auth endpoints. Each one follows api/openapi.yaml exactly: paths,
bodies, status codes, error codes and the messages the screens show."""

from flask import current_app, jsonify, redirect, request
from flask_jwt_extended import current_user

from app.auth import bp, google
from app.auth.email_links import send_password_reset_email, send_verification_email, use_token
from app.auth.schemas import (
    CompleteProfileSchema,
    EmailOnlySchema,
    GoogleSchema,
    LogInSchema,
    ResetPasswordSchema,
    SignUpSchema,
    UpdateMeSchema,
)
from app.auth.sessions import (
    access_token_for,
    clear_refresh_cookie,
    end_all_sessions,
    end_session,
    renew_session,
    set_refresh_cookie,
    start_session,
)
from app.clock import now
from app.errors import ApiError
from app.extensions import db, email_and_address, limiter
from app.logs import identify, log
from app.models import Role, User
from app.models.tokens import EmailPurpose
from app.security import client_header_required, role_required


def body(schema):
    """The request's JSON, checked by `schema` (422 VALIDATION if not)."""
    data = request.get_json(silent=True)
    if data is None:
        raise ApiError(400, "BAD_REQUEST", "The request body must be JSON.")
    return schema().load(data)


def find_user(email):
    return db.session.scalar(db.select(User).where(User.email == email))


def signed_in(user, status=200):
    """The LoginResponse, with a new refresh cookie."""
    identify(user)
    log.info("login.succeeded")
    response = jsonify({"user": user.to_json(), "accessToken": access_token_for(user)})
    response.status_code = status
    set_refresh_cookie(response, start_session(user))
    db.session.commit()
    return response


def consented(user):
    user.consented_at = now()
    user.consent_version = current_app.config["LEGAL_VERSION"]


# ── Logging in and sessions ─────────────────────────────────────────────


@bp.post("/auth/login")
# Log in and sign up: 5 tries a minute, then 429 RATE_LIMITED.
@limiter.limit("5 per minute", key_func=email_and_address)
def log_in():
    values = body(LogInSchema)
    user = find_user(values["email"])
    if user is None:
        User.check_unknown_password(values["password"])
    # One message for a wrong email and a wrong password: nobody can find out
    # which emails have accounts.
    if user is None or not user.is_active or not user.check_password(values["password"]):
        # No email in the log: it is personal, and the request_id is enough.
        log.info("login.failed", reason="unknown_email" if user is None else "wrong_password")
        raise ApiError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")
    if not user.is_verified:
        log.info("login.failed", reason="email_not_verified", user_id=str(user.id))
        raise ApiError(
            403,
            "EMAIL_NOT_VERIFIED",
            "Confirm your email first. We sent you a link when you signed up.",
        )
    return signed_in(user)


@bp.post("/auth/refresh")
@client_header_required
def restore_session():
    raw = request.cookies.get(current_app.config["REFRESH_COOKIE_NAME"])
    try:
        user, new_raw = renew_session(raw)
    except ApiError:
        response = jsonify(
            {"error": {"code": "UNAUTHENTICATED", "message": "Log in to continue.", "fields": None}}
        )
        response.status_code = 401
        return clear_refresh_cookie(response)
    response = jsonify({"user": user.to_json(), "accessToken": access_token_for(user)})
    set_refresh_cookie(response, new_raw)
    db.session.commit()
    return response


@bp.post("/auth/logout")
@client_header_required
def log_out():
    end_session(request.cookies.get(current_app.config["REFRESH_COOKIE_NAME"]))
    db.session.commit()
    return clear_refresh_cookie(current_app.response_class(status=204))


# ── Signing up and confirming the email ─────────────────────────────────


@bp.post("/auth/signup")
@limiter.limit("5 per minute")
def sign_up():
    values = body(SignUpSchema)
    if find_user(values["email"]):
        raise ApiError(
            409, "EMAIL_TAKEN", "An account with this email already exists. Try logging in."
        )
    # Only parents sign up; the office creates driver accounts.
    user = User(
        role=Role.PARENT, name=values["full_name"], email=values["email"], phone=values["phone"]
    )
    user.set_password(values["password"])
    consented(user)
    db.session.add(user)
    db.session.flush()
    send_verification_email(user)
    db.session.commit()
    log.info("signup.created", user_id=str(user.id))
    return jsonify({"email": user.email}), 201


# Where each role lands in the front end (frontend/src/config/roles.js).
ROLE_HOME = {Role.PARENT: "/parent", Role.DRIVER: "/driver", Role.ADMIN: "/admin"}


@bp.get("/auth/verify-email")
def verify_email():
    """The link in the confirmation email. Confirms the address and signs the
    person in (the refresh cookie), so they land on their home page instead
    of logging in again. The link works once, for 24 hours."""
    frontend = current_app.config["FRONTEND_URL"]
    token = use_token(request.args.get("token"), EmailPurpose.VERIFY)
    if token is None or not token.user.is_active:
        db.session.rollback()
        return redirect(f"{frontend}/link-expired")
    user = token.user
    user.email_verified_at = user.email_verified_at or now()
    response = redirect(f"{frontend}{ROLE_HOME[user.role]}?welcome=1")
    set_refresh_cookie(response, start_session(user))
    db.session.commit()
    return response


@bp.post("/auth/resend-verification")
@limiter.limit("5 per minute")
def resend_verification():
    values = body(EmailOnlySchema)
    user = find_user(values["email"])
    # Always 204: the answer mustn't reveal which emails have accounts.
    if user and user.is_active and not user.is_verified:
        send_verification_email(user)
        db.session.commit()
    return "", 204


# ── Google ──────────────────────────────────────────────────────────────


@bp.post("/auth/google")
@limiter.limit("5 per minute")
def continue_with_google():
    values = body(GoogleSchema)
    google_user = google.verify_google_credential(values["credential"])

    user = db.session.scalar(db.select(User).where(User.google_sub == google_user["sub"]))
    user = user or find_user(google_user["email"])
    if user is not None:
        if not user.is_active:
            raise google.INVALID
        # Google checked the address, so the account is linked and confirmed.
        user.google_sub = google_user["sub"]
        user.email_verified_at = user.email_verified_at or now()
        return signed_in(user)

    return jsonify(
        {
            "needsProfile": True,
            "email": google_user["email"],
            "name": google_user["name"],
            "signupToken": google.make_signup_token(google_user),
        }
    )


@bp.post("/auth/complete-profile")
def complete_profile():
    values = body(CompleteProfileSchema)
    google_user = google.read_signup_token(values["signup_token"])
    if find_user(google_user["email"]):
        raise ApiError(
            409, "EMAIL_TAKEN", "An account with this email already exists. Try logging in."
        )
    user = User(
        role=Role.PARENT,
        name=values["full_name"],
        email=google_user["email"],
        phone=values["phone"],
        google_sub=google_user["sub"],
        email_verified_at=now(),
    )
    consented(user)
    db.session.add(user)
    db.session.flush()
    return signed_in(user, status=201)


# ── Passwords ───────────────────────────────────────────────────────────


@bp.post("/auth/forgot-password")
@limiter.limit("5 per minute")
def forgot_password():
    values = body(EmailOnlySchema)
    user = find_user(values["email"])
    if user and user.is_active:
        send_password_reset_email(user)
        db.session.commit()
    return "", 204


@bp.post("/auth/reset-password")
@limiter.limit("10 per minute")
def reset_password():
    values = body(ResetPasswordSchema)
    token = use_token(values["token"], EmailPurpose.RESET)
    if token is None:
        raise ApiError(400, "LINK_EXPIRED", "This link has expired. Ask for a new one.")
    user = token.user
    user.set_password(values["password"])
    # Opening the emailed link proves the address too.
    user.email_verified_at = user.email_verified_at or now()
    end_all_sessions(user)
    db.session.commit()
    log.info("password.reset", user_id=str(user.id))
    return "", 204


# ── The signed-in account ───────────────────────────────────────────────


@bp.get("/me")
@role_required()
def get_me():
    return jsonify(current_user.to_json())


@bp.patch("/me")
@role_required()
def update_me():
    values = body(UpdateMeSchema)
    current_user.language = values["language"]
    db.session.commit()
    return jsonify(current_user.to_json())


@bp.get("/health")
def health():
    """For hosting checks: the API is up and can reach the database."""
    db.session.execute(db.text("SELECT 1"))
    return jsonify({"status": "ok"})
