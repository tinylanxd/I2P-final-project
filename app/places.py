"""Restaurants saved in a file, for when the live OpenStreetMap search fails.

app/data/nearby_places.db holds the places around one centre. It is made by
tools/build_places.py, is in Git, and is only read here.
"""

import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from .picker import distance_m

DATABASE = Path(__file__).resolve().parent / "data" / "nearby_places.db"
METRES_PER_DEGREE = 111_000  # of latitude, rounded down so the box is never too small


def save(path, elements, latitude, longitude, radius_m, saved_on):
    """Write a new database file with these OpenStreetMap elements."""
    rows = []
    for element in elements:
        point = element.get("center", element)  # ways and relations have a center
        tags = json.dumps(element["tags"], ensure_ascii=False)
        rows.append((element["type"], element["id"], point["lat"], point["lon"], tags))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE info (latitude REAL, longitude REAL, radius_m REAL, saved_on TEXT)")
        db.execute(
            "CREATE TABLE places (type TEXT, id INTEGER, latitude REAL, longitude REAL,"
            " tags TEXT, PRIMARY KEY (type, id))"
        )
        db.execute("CREATE INDEX places_position ON places (latitude, longitude)")
        db.execute("INSERT INTO info VALUES (?, ?, ?, ?)", (latitude, longitude, radius_m, saved_on))
        db.executemany("INSERT INTO places VALUES (?, ?, ?, ?, ?)", rows)


def find(lat, lon, radius_m):
    """(elements, date they were saved) for a circle, or None.

    None means that the circle is not completely inside the saved area, or that
    the file is missing or broken. The elements look like those from Overpass;
    some may lie just outside the circle.
    """
    d_lat = radius_m / METRES_PER_DEGREE
    d_lon = d_lat / max(math.cos(math.radians(lat)), 0.01)
    try:
        with closing(sqlite3.connect(f"{DATABASE.as_uri()}?mode=ro", uri=True)) as db:
            centre_lat, centre_lon, saved_radius, saved_on = db.execute(
                "SELECT latitude, longitude, radius_m, saved_on FROM info"
            ).fetchone()
            if distance_m(lat, lon, centre_lat, centre_lon) + radius_m > saved_radius:
                return None
            rows = db.execute(
                "SELECT type, id, latitude, longitude, tags FROM places"
                " WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (lat - d_lat, lat + d_lat, lon - d_lon, lon + d_lon),
            ).fetchall()
        elements = [
            {"type": kind, "id": osm_id, "lat": latitude, "lon": longitude, "tags": json.loads(tags)}
            for kind, osm_id, latitude, longitude, tags in rows
        ]
    except (sqlite3.Error, TypeError, ValueError):
        return None
    return elements, saved_on
