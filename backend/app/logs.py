"""Structured logs (structlog).

Every log line is a set of named fields, not a sentence to pick apart:

    2026-11-28T19:04:11Z [info] request  method=POST path=/api/v1/auth/login
        status=401 duration_ms=212.4 request_id=5f2c… user_id=None

In development the lines are coloured and easy to read; in production
(`LOG_FORMAT=json`) each line is one JSON object, which hosting log viewers
can search and count ("every 500 in the last hour", "all requests of
request_id 5f2c…").

Each request gets a `request_id` (the caller's `X-Request-ID` if it sends a
sensible one, otherwise a new one), added to every line logged while the
request runs and sent back in the `X-Request-ID` header, so a parent's
"it failed at 7:02" can be traced through every line it caused.

Never log secrets or personal details: no passwords, tokens, cookies,
request bodies, query strings (they can hold one-time tokens), emails or
phone numbers. Log the user's id instead.

Use it anywhere:

    from app.logs import log
    log.info("trip.started", trip_id=trip.id)
"""

import logging
import re
import sys
import time
import uuid

import structlog
from flask import g, request

log = structlog.get_logger("fika")

_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")

# Requests that would fill the log with noise: hosting health checks.
_QUIET_PATHS = {"/api/v1/health"}


def configure_logging(app):
    as_json = app.config["LOG_FORMAT"] == "json"
    level = logging.getLevelName(app.config["LOG_LEVEL"].upper())

    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    renderer = (
        structlog.processors.JSONRenderer()
        if as_json
        else structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())
    )
    structlog.configure(
        processors=[
            *shared,
            structlog.stdlib.filter_by_level,
            structlog.processors.StackInfoRenderer(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    # Flask's, SQLAlchemy's and other libraries' own log lines go through the
    # same formatter, so the whole log has one shape.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info if as_json else _keep,
                renderer,
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # Werkzeug's own "GET /path 200" lines repeat ours (and print query
    # strings, which can hold one-time tokens), so they are dropped; its
    # start-up lines ("Running on http://127.0.0.1:5000") stay.
    werkzeug = logging.getLogger("werkzeug")
    werkzeug.setLevel(logging.INFO)
    werkzeug.filters = [_NoAccessLines()]
    app.logger.handlers.clear()
    app.logger.propagate = True

    app.before_request(_start_request)
    app.after_request(_finish_request)


class _NoAccessLines(logging.Filter):
    def filter(self, record):
        # Werkzeug writes each request as '127.0.0.1 - - [date] "GET /path HTTP/1.1" 200 -'.
        message = record.getMessage()
        return not (" - - [" in message and " HTTP/" in message)


def _keep(_logger, _name, event):
    return event


def _start_request():
    g.request_started = time.perf_counter()
    sent = request.headers.get("X-Request-ID", "")
    g.request_id = sent if _REQUEST_ID.match(sent) else uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=g.request_id)


def _finish_request(response):
    started = g.pop("request_started", None)
    duration_ms = round((time.perf_counter() - started) * 1000, 1) if started else None
    level = "debug" if request.path in _QUIET_PATHS else "info"
    if response.status_code >= 500:
        level = "error"
    getattr(log, level)(
        "request",
        method=request.method,
        path=request.path,
        status=response.status_code,
        duration_ms=duration_ms,
    )
    if getattr(g, "request_id", None):
        response.headers["X-Request-ID"] = g.request_id
    structlog.contextvars.clear_contextvars()
    return response


def identify(user):
    """Adds the signed-in user to the rest of this request's log lines."""
    structlog.contextvars.bind_contextvars(user_id=str(user.id), role=user.role.value)
