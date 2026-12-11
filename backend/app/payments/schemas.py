"""Request bodies for Fee settings (api/openapi.yaml, TermForm). The
messages are the front end's (src/lib/validation/term-schema.js), so a field
shows the same sentence whether the browser or the server caught it."""

import re
from datetime import date, timedelta

from marshmallow import ValidationError, fields, validate, validates_schema

from app.validation import StrictSchema

# The first instalment can fall due up to this long before the term opens,
# so families pay before the first run (Term 1 is due on 1 January).
EARLY_DUE_DAYS = 31

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DateKey(fields.Field):
    """A YYYY-MM-DD date, loaded as a date."""

    def __init__(self, message, **kwargs):
        super().__init__(
            error_messages={"required": message, "null": message, "invalid": message}, **kwargs
        )

    def _deserialize(self, value, attr, data, **kwargs):
        if not isinstance(value, str) or not DATE.match(value.strip()):
            raise self.make_error("invalid")
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            raise self.make_error("invalid") from None


class Fee(fields.Field):
    """Whole, even shillings from 1,000 to 200,000. The form's field is text,
    so "15,000" and "15 000" are accepted as well as 15000."""

    default_error_messages = {"required": "Enter the fee", "null": "Enter the fee"}

    def _deserialize(self, value, attr, data, **kwargs):
        if isinstance(value, bool):
            raise ValidationError("Enter the fee in shillings, like 15000")
        text = re.sub(r"[\s,]", "", str(value))
        if not text:
            raise ValidationError("Enter the fee")
        try:
            number = float(text)
        except ValueError:
            raise ValidationError("Enter the fee in shillings, like 15000") from None
        if not number.is_integer():
            raise ValidationError("Use whole shillings")
        if number < 1000:
            raise ValidationError("The fee is at least KES 1,000")
        if number > 200000:
            raise ValidationError("Check the fee: at most KES 200,000")
        if number % 2:
            raise ValidationError("Use an even amount, so the one-way fee is whole shillings")
        return int(number)


class TermFormSchema(StrictSchema):
    """PUT /admin/terms/{id} and its preview: one term in Fee settings."""

    opens = DateKey("Choose the opening date", required=True)
    closes = DateKey("Choose the closing date", required=True)
    fee = Fee(required=True)
    due_dates = fields.List(
        DateKey("Choose the due date"),
        required=True,
        data_key="dueDates",
        validate=[
            validate.Length(min=1, error="Add at least one due date"),
            validate.Length(max=3, error="Use at most three instalments"),
        ],
        error_messages={"required": "Add at least one due date"},
    )

    @validates_schema(skip_on_field_errors=False)
    def dates_in_order(self, data, **kwargs):
        """Every date problem at once, so one tap on Save shows them all."""
        errors = {}
        opens, closes = data.get("opens"), data.get("closes")
        if opens and closes and closes <= opens:
            errors["closes"] = ["Make this after the opening date"]

        due_errors = {}
        dues = data.get("due_dates") or []
        for index, due in enumerate(dues):
            before = dues[index - 1] if index > 0 else None
            if before and due <= before:
                due_errors[index] = ["Make this after the instalment before"]
            elif closes and due > closes:
                due_errors[index] = ["Make this before the term closes"]
            elif index == 0 and opens and due < opens - timedelta(days=EARLY_DUE_DAYS):
                due_errors[index] = ["Make this no more than a month before the term opens"]
        if due_errors:
            errors["dueDates"] = due_errors
        if errors:
            raise ValidationError(errors)
