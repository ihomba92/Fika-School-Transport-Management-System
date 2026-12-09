"""Distances and driving minutes on Nairobi roads, without a router: shared
by placing children (app/students/placement.py) and timing routes
(app/routing.py) when the router can't be reached."""

import math

ROAD_FACTOR = 1.4
KM_PER_HOUR = 20
STOP_MINUTES = 1
EARTH_METRES = 6_371_000


def metres(a, b):
    """Straight-line distance between two [lat, lng] points."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_METRES * math.asin(math.sqrt(h))


def road_minutes(straight_metres):
    """Minutes to drive a straight-line distance through Nairobi traffic."""
    return straight_metres * ROAD_FACTOR / (KM_PER_HOUR * 1000 / 60)
