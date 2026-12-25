"""Save the restaurants around NTHU into app/data/nearby_places.db.

    .venv\\Scripts\\python tools/build_places.py

The website uses that file when the live OpenStreetMap search fails (see
app/places.py). Run this again to refresh it, then commit the file. If the
download fails, the old file is kept.
"""

import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import osm, places  # noqa: E402

LATITUDE, LONGITUDE = 24.795, 120.994  # National Tsing Hua University, Hsinchu
RADIUS_M = 5000
TAGS = {
    "amenity", "name", "name:zh", "name:en", "opening_hours",
    "addr:full", "addr:city", "addr:district", "addr:street", "addr:housenumber",
}


def usable(elements):
    """The places that a search can show, with only the tags it uses."""
    kept = []
    for element in elements:
        tags = {key: value for key, value in element.get("tags", {}).items() if key in TAGS}
        named = tags.get("name") or tags.get("name:zh") or tags.get("name:en")
        if named and ("lat" in element or "center" in element):
            kept.append({**element, "tags": tags})
    return kept


def main():
    try:
        elements = usable(osm.fetch_elements(LATITUDE, LONGITUDE, RADIUS_M))
    except osm.OsmError as error:
        sys.exit(f"Download failed, the old file is kept: {error}")
    if not elements:
        sys.exit("The map server sent no places, the old file is kept.")

    places.DATABASE.parent.mkdir(exist_ok=True)
    new_file = places.DATABASE.with_suffix(".new")
    new_file.unlink(missing_ok=True)
    today = datetime.now(osm.TAIWAN_TZ).date().isoformat()
    places.save(new_file, elements, LATITUDE, LONGITUDE, RADIUS_M, today)
    os.replace(new_file, places.DATABASE)
    size_kb = places.DATABASE.stat().st_size // 1024
    print(f"Saved {len(elements)} places ({size_kb} KB) in {places.DATABASE}")


if __name__ == "__main__":
    main()
