"""The current time, always timezone-aware (UTC). Tests can replace `now`."""

from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc)
