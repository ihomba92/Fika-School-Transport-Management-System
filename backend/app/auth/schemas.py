"""Request bodies for the Auth endpoints (api/openapi.yaml, Auth)."""

from marshmallow import fields, validate

from app.validation import (
    Email,
    KenyanPhone,
    StrictSchema,
    check_new_password,
    consent_field,
    full_name,
)


class LogInSchema(StrictSchema):
    email = Email(required=True)
    password = fields.String(
        required=True,
        validate=validate.Length(min=1, error="Enter your password"),
        error_messages={"required": "Enter your password"},
    )


class SignUpSchema(StrictSchema):
    full_name = full_name(data_key="fullName")
    phone = KenyanPhone(required=True)
    email = Email(required=True)
    password = fields.String(required=True, validate=check_new_password)
    consent = consent_field()


class EmailOnlySchema(StrictSchema):
    email = Email(required=True)


class GoogleSchema(StrictSchema):
    credential = fields.String(required=True)


class CompleteProfileSchema(StrictSchema):
    signup_token = fields.String(required=True, data_key="signupToken")
    full_name = full_name(data_key="fullName")
    phone = KenyanPhone(required=True)
    consent = consent_field()


class ResetPasswordSchema(StrictSchema):
    token = fields.String(required=True)
    password = fields.String(required=True, validate=check_new_password)


class UpdateMeSchema(StrictSchema):
    language = fields.String(
        required=True,
        validate=validate.OneOf(["en", "sw"], error="Choose English or Kiswahili."),
    )
