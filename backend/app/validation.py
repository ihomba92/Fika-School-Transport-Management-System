"""Checks shared by many request bodies.

The messages are the same sentences as the front end's Zod schemas
(frontend/src/lib/validation/), because the front end shows the server's
message on the field, translated with the same key.
"""

import re

from marshmallow import EXCLUDE, Schema, ValidationError, fields, pre_load, validate

PHONE_MESSAGE = "Enter a Kenyan mobile number, for example 712 345 678"


def normalize_kenyan_phone(value):
    """0712 345 678, 712345678, +254 712 345 678 … → +254712345678, or None.

    The same rules as frontend/src/lib/validation/phone.js.
    """
    digits = re.sub(r"[\s-]", "", value or "").removeprefix("+")
    local = digits[3:] if digits.startswith("254") else re.sub(r"^0", "", digits)
    return f"+254{local}" if re.fullmatch(r"[71]\d{8}", local) else None


class KenyanPhone(fields.String):
    default_error_messages = {"required": "Enter your phone number"}

    def _deserialize(self, value, attr, data, **kwargs):
        text = super()._deserialize(value, attr, data, **kwargs).strip()
        if not text:
            raise ValidationError(self.error_messages["required"])
        phone = normalize_kenyan_phone(text)
        if not phone:
            raise ValidationError(PHONE_MESSAGE)
        return phone


class Email(fields.String):
    default_error_messages = {"required": "Enter your email address"}

    def _deserialize(self, value, attr, data, **kwargs):
        text = super()._deserialize(value, attr, data, **kwargs).strip().lower()
        if not text:
            raise ValidationError(self.error_messages["required"])
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text) or len(text) > 254:
            raise ValidationError("Enter a valid email address")
        return text


def check_new_password(value):
    if len(value) < 8:
        raise ValidationError("Use at least 8 characters")
    if not re.search(r"[A-Za-z]", value):
        raise ValidationError("Include at least one letter")
    if not re.search(r"\d", value):
        raise ValidationError("Include at least one number")
    if not re.search(r"[^A-Za-z0-9]", value):
        raise ValidationError("Include at least one special character, such as ! @ # or ?")


def full_name(**kwargs):
    return fields.String(
        required=True,
        validate=[
            validate.Length(min=2, error="Enter your full name"),
            validate.Length(max=100, error="Name is too long"),
        ],
        error_messages={"required": "Enter your full name"},
        **kwargs,
    )


def consent_field():
    def must_agree(value):
        if value is not True:
            raise ValidationError("Please agree to the terms and privacy notice to continue")

    return fields.Boolean(
        required=True,
        validate=must_agree,
        error_messages={"required": "Please agree to the terms and privacy notice to continue"},
    )


class StrictSchema(Schema):
    """Trims text fields; unknown keys are ignored (the front end may send more)."""

    class Meta:
        unknown = EXCLUDE

    @pre_load
    def trim(self, data, **kwargs):
        if not isinstance(data, dict):
            raise ValidationError("The request body must be a JSON object.", "_schema")
        return {
            k: v.strip() if isinstance(v, str) and k != "password" else v for k, v in data.items()
        }
