"""Remember the location the browser shares, in the Flask session only.

The browser side lives in static/location.js. The location is never written to
the database or to logs. It is forgotten on logout, and on the first request made
more than MAX_AGE seconds after it was shared.
"""

import math
import time
from typing import NamedTuple

from flask import Blueprint, request, session

bp = Blueprint("location", __name__)

SESSION_KEY = "location"
TIME_KEY = "location_time"  # when it was shared, in seconds since 1970
MAX_AGE = 60 * 60
KEYS = ("latitude", "longitude", "accuracy")


class Location(NamedTuple):
    latitude: float
    longitude: float
    accuracy: float  # metres


def is_number(value):
    # bool is a subclass of int, but `true` is not a coordinate.
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def parse_location(data):
    """Return a Location from a decoded JSON body, or None if it is invalid."""
    if not isinstance(data, dict):
        return None
    if not all(key in data and is_number(data[key]) for key in KEYS):
        return None
    location = Location(*(float(data[key]) for key in KEYS))
    if not (
        -90 <= location.latitude <= 90
        and -180 <= location.longitude <= 180
        and location.accuracy >= 0
    ):
        return None
    return location


def get_user_location():
    """Return the location the browser last shared in this session, or None."""
    stored = session.get(SESSION_KEY)
    if not isinstance(stored, list) or len(stored) != len(KEYS):
        return None
    return parse_location(dict(zip(KEYS, stored)))


def clear_location():
    session.pop(SESSION_KEY, None)
    session.pop(TIME_KEY, None)


@bp.before_app_request
def forget_old_location():
    """Logins last for weeks, so the location needs a time limit of its own."""
    if SESSION_KEY not in session:
        return
    shared_at = session.get(TIME_KEY)
    if not is_number(shared_at) or not 0 <= time.time() - shared_at <= MAX_AGE:
        clear_location()


@bp.post("/location")
def store_location():
    location = parse_location(request.get_json(silent=True))
    if location is None:
        return {"error": "invalid location"}, 400
    session[SESSION_KEY] = list(location)
    session[TIME_KEY] = int(time.time())
    return "", 204


@bp.delete("/location")
def forget_location():
    clear_location()
    return "", 204
