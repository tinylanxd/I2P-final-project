"""Find restaurants near the user on OpenStreetMap and add them to "my restaurants".

The user's position comes from location.py (the browser shares it, and it lives
only in the session). The OpenStreetMap search itself is in osm.py. When it fails,
places saved in a file are shown instead, where there are any (places.py).
"""

from flask import Blueprint, current_app, render_template, request, session

from .auth import login_required
from .i18n import t
from .location import get_user_location, is_number
from .maps import map_url
from .models import Restaurant, db
from .osm import RADIUS_M, SAVED_AFTER_S, OsmError, search_nearby, search_saved
from .picker import distance_m
from .restaurants import LIMITS

bp = Blueprint("nearby", __name__, url_prefix="/nearby")

# The same name within this distance counts as the restaurant already saved.
SAME_PLACE_M = 100


def fit(text, key):
    """Trim a text from OpenStreetMap to what the restaurant table allows."""
    return text.strip()[: LIMITS[key]]


def my_restaurant_rows(me):
    return db.session.execute(
        db.select(Restaurant.name, Restaurant.latitude, Restaurant.longitude).where(
            Restaurant.user_id == me
        )
    ).all()


def already_in_list(known, name, latitude, longitude):
    """Is there already a restaurant of the user with this name at this place?

    `known` holds (name, latitude, longitude) of the user's own restaurants. A
    same-name restaurant without coordinates counts too, since it was probably
    typed in by hand.
    """
    for known_name, known_lat, known_lon in known:
        if known_name != name:
            continue
        if known_lat is None or known_lon is None:
            return True
        if distance_m(latitude, longitude, known_lat, known_lon) <= SAME_PLACE_M:
            return True
    return False


def parse_new_restaurant(data):
    """The restaurant fields from a decoded JSON body, or None if it is invalid."""
    if not isinstance(data, dict):
        return None
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    latitude, longitude = data.get("latitude"), data.get("longitude")
    if not (
        is_number(latitude)
        and is_number(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    ):
        return None
    address, category = data.get("address", ""), data.get("category", "")
    return {
        "name": fit(name, "name"),
        "address": fit(address, "address") if isinstance(address, str) else "",
        "category": fit(category, "category") if isinstance(category, str) else "",
        "latitude": float(latitude),
        "longitude": float(longitude),
    }


@bp.get("/")
@login_required
def page():
    return render_template("nearby.html", radius_km=RADIUS_M / 1000)


@bp.get("/search")
@login_required
def search():
    """GET /nearby/search?open_now=1 -> JSON list, using the position in the session."""
    location = get_user_location()
    if location is None:
        return {"error": t("沒有取得你的位置，請先允許瀏覽器定位")}, 400

    open_now_only = request.args.get("open_now", "").lower() in ("1", "true", "on")
    circle = (location.latitude, location.longitude, RADIUS_M, open_now_only)
    saved = search_saved(*circle)
    saved_on = None  # set when the saved places are shown
    try:
        restaurants = search_nearby(
            *circle, time_limit_s=None if saved is None else SAVED_AFTER_S
        )
    except OsmError as error:
        # Log only the kind of error: the position must never end up in the logs.
        current_app.logger.warning("OpenStreetMap search failed: %s", error)
        if saved is None:
            return {"error": t("地圖服務暫時無法使用，請等一分鐘再試一次")}, 502
        restaurants, saved_on = saved

    known = my_restaurant_rows(session["user_id"])
    for restaurant in restaurants:
        restaurant["map_url"] = map_url(
            restaurant["name"],
            restaurant["address"],
            restaurant["latitude"],
            restaurant["longitude"],
        )
        restaurant["already_added"] = already_in_list(
            known,
            fit(restaurant["name"], "name"),
            restaurant["latitude"],
            restaurant["longitude"],
        )
    return {
        "radius_m": RADIUS_M,
        "count": len(restaurants),
        "restaurants": restaurants,
        "saved_on": saved_on,
    }


@bp.post("/add")
@login_required
def add():
    """Save a restaurant found on OpenStreetMap as one of my own (private) restaurants."""
    me = session["user_id"]
    fields = parse_new_restaurant(request.get_json(silent=True))
    if fields is None:
        return {"ok": False, "error": "invalid restaurant"}, 400

    if already_in_list(
        my_restaurant_rows(me), fields["name"], fields["latitude"], fields["longitude"]
    ):
        return {"ok": True, "added": False}

    db.session.add(Restaurant(user_id=me, is_public=False, **fields))
    db.session.commit()
    return {"ok": True, "added": True}
