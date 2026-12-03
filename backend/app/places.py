"""Street names for map pins (FR-2.2): when a parent places a pin or uses
their phone's location, the form fills in "Street, estate or building".

Uses OpenStreetMap's Nominatim reverse geocoder, following its usage policy
(https://operations.osmfoundation.org/policies/nominatim/): the app names
itself in the User-Agent, sends at most one request a second, and keeps
answers so the same spot is never asked twice. A school's parents placing
pins stay far below that. A busier install can point GEOCODER_URL at a paid
Nominatim-compatible service instead.
"""

import threading
import time
from functools import lru_cache

import requests
from flask import current_app

from app.logs import log

_lock = threading.Lock()
_last_request = 0.0
ONE_SECOND = 1.0
TIMEOUT_SECONDS = 4


def address_at(latitude, longitude):
    """A short address a driver can find ("Ngong Rd, Kilimani"), or None when
    the service has nothing or can't be reached. The parent can always type it."""
    config = current_app.config
    # About 1 m apart counts as the same spot.
    return _cached(
        round(latitude, 5),
        round(longitude, 5),
        config["GEOCODER_URL"],
        config["GEOCODER_USER_AGENT"],
    )


@lru_cache(maxsize=2048)
def _cached(latitude, longitude, url, user_agent):
    found = _ask(latitude, longitude, url, user_agent)
    return short_address(found) if found else None


def _ask(latitude, longitude, url, user_agent):
    global _last_request
    with _lock:
        wait = _last_request + ONE_SECOND - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        try:
            response = requests.get(
                url,
                params={
                    "lat": latitude,
                    "lon": longitude,
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "zoom": 18,
                    "accept-language": "en",
                },
                headers={"User-Agent": user_agent},
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as error:
            log.warning("geocoder.failed", error=type(error).__name__)
            return None


STREET_KEYS = ("road", "pedestrian", "footway", "residential", "path")
AREA_KEYS = ("neighbourhood", "suburb", "quarter", "city_district", "village", "town")


def short_address(found):
    """Nominatim's answer → "Ngong Rd, Kilimani": the building or street and
    the estate or area, which is what a Nairobi driver navigates by. None
    when the answer has neither."""
    parts = (found or {}).get("address") or {}
    street = next((parts[k] for k in STREET_KEYS if parts.get(k)), None)
    if not street and parts.get("building"):
        street = parts["building"]
    if not street and found.get("name"):
        street = found["name"]
    area = next((parts[k] for k in AREA_KEYS if parts.get(k)), None)
    words = [w for w in (street, area) if w]
    if not words:
        return None
    # Keep it within the form's 200 characters.
    return ", ".join(dict.fromkeys(words))[:200]
