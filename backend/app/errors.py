"""One error format for every answer (api/openapi.yaml, Errors):

    { "error": { "code": "BUS_FULL", "message": "...", "fields": null } }

`message` is the sentence the screen shows. For parents, drivers and the
sign-in screens it is also the front end's Kiswahili translation key, so it
must match the contract word for word.
"""

from flask import jsonify
from marshmallow import ValidationError
from werkzeug.exceptions import HTTPException

from app.logs import log


class ApiError(Exception):
    def __init__(self, status, code, message, fields=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields


def error_response(status, code, message, fields=None):
    body = {"error": {"code": code, "message": message, "fields": fields}}
    return jsonify(body), status


def _first_messages(messages, prefix=""):
    """Marshmallow's {"pickup": {"address": ["..."]}} → {"pickup.address": "..."}."""
    flat = {}
    for key, value in messages.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(_first_messages(value, f"{path}."))
        elif isinstance(value, list):
            flat[path] = str(value[0])
        else:
            flat[path] = str(value)
    return flat


HTTP_CODES = {
    400: ("BAD_REQUEST", "The request could not be read."),
    404: ("NOT_FOUND", "We could not find that."),
    405: ("METHOD_NOT_ALLOWED", "That action isn't possible here."),
    413: ("TOO_LARGE", "Use a photo under 5 MB"),
    429: ("RATE_LIMITED", "Too many tries. Wait a minute and try again."),
}


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def api_error(error):
        return error_response(error.status, error.code, error.message, error.fields)

    @app.errorhandler(ValidationError)
    def validation_error(error):
        return error_response(
            422, "VALIDATION", "Check the highlighted fields.", _first_messages(error.messages)
        )

    @app.errorhandler(HTTPException)
    def http_error(error):
        code, message = HTTP_CODES.get(error.code, ("ERROR", error.description))
        return error_response(error.code, code, message)

    @app.errorhandler(Exception)
    def unexpected_error(error):
        # The traceback goes to the log with this request's request_id; the
        # person only sees a short message.
        log.exception("unhandled_error", error=type(error).__name__)
        return error_response(500, "SERVER_ERROR", "Something went wrong. Try again.")
