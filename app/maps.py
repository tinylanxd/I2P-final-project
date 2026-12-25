"""Google Maps links for restaurants."""

from urllib.parse import quote


def map_url(name="", address="", latitude=None, longitude=None):
    """A Google Maps link for a restaurant, or None when its place is unknown.

    It searches for the name and address near the coordinates, because Google
    opens the shop's own page (overview, menu, reviews) when one place clearly
    matches. Coordinates alone would only drop a pin.
    """
    has_coordinates = latitude is not None and longitude is not None
    if not address and not has_coordinates:
        return None
    if not name and has_coordinates:
        return f"https://www.google.com/maps?q={latitude},{longitude}"
    words = quote(f"{name} {address}".strip(), safe="")
    if has_coordinates:
        return f"https://www.google.com/maps/search/{words}/@{latitude},{longitude},17z"
    return f"https://www.google.com/maps/search/?api=1&query={words}"
