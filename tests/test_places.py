import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from app import osm, places
from tools import build_places

CENTRE = (24.795, 120.994)
METRES_PER_DEGREE_LAT = 111195
NOON = datetime(2026, 11, 12, 12, 0)


def north(metres):
    return CENTRE[0] + metres / METRES_PER_DEGREE_LAT


def element(osm_id, name, lat, **tags):
    return {"type": "node", "id": osm_id, "lat": lat, "lon": CENTRE[1],
            "tags": {"amenity": "restaurant", "name": name, **tags}}


class PlacesTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "places.db"
        patcher = patch.object(places, "DATABASE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def save(self, *elements):
        places.save(self.file, elements, *CENTRE, 5000, "2026-12-25")

    def test_results_look_like_live_ones(self):
        way = {"type": "way", "id": 1, "center": {"lat": north(900), "lon": CENTRE[1]},
               "tags": {"amenity": "cafe", "name": "咖啡"}}
        self.save(way, element(1, "近", north(300), opening_hours="Mo-Su 09:00-18:00"),
                  element(2, "太遠", north(1600)))

        results, saved_on = osm.search_saved(*CENTRE, now=NOON)

        self.assertEqual(saved_on, "2026-12-25")
        self.assertEqual([r["name"] for r in results], ["近", "咖啡"])
        self.assertEqual([r["osm_id"] for r in results], ["node/1", "way/1"])
        self.assertEqual([r["open_now"] for r in results], [True, None])
        self.assertAlmostEqual(results[0]["distance_m"], 300, delta=2)

    def test_places_at_the_edge_of_the_circle_are_found(self):
        east = element(1, "東", CENTRE[0])
        east["lon"] += 1490 / (METRES_PER_DEGREE_LAT * 0.9078)  # cos(24.795 degrees)
        self.save(east, element(2, "北", north(1490)), element(3, "南", north(-1490)))

        self.assertEqual(len(osm.search_saved(*CENTRE)[0]), 3)

    def test_the_whole_circle_must_be_saved(self):
        self.save(element(1, "店", north(3400)))

        self.assertEqual(len(osm.search_saved(north(3450), CENTRE[1])[0]), 1)
        self.assertIsNone(osm.search_saved(north(3550), CENTRE[1]))

    def test_a_missing_or_broken_file_is_not_an_error(self):
        self.assertIsNone(osm.search_saved(*CENTRE))
        self.assertFalse(self.file.exists())
        self.file.write_bytes(b"not a database" * 100)
        self.assertIsNone(osm.search_saved(*CENTRE))

    def test_build_keeps_only_what_a_search_shows(self):
        found = [element(1, "店", north(10), phone="123"), element(2, "", north(20))]
        with patch.object(osm, "fetch_elements", return_value=found), patch("builtins.print"):
            build_places.main()

        elements, _ = places.find(*CENTRE, 1500)
        self.assertEqual([e["tags"] for e in elements], [{"amenity": "restaurant", "name": "店"}])

    def test_a_failed_build_keeps_the_old_file(self):
        self.save(element(1, "舊", north(10)))
        for case in ({"side_effect": osm.OsmError("down")}, {"return_value": []}):
            with self.subTest(case=case), patch.object(osm, "fetch_elements", **case):
                with self.assertRaises(SystemExit):
                    build_places.main()
                self.assertEqual(len(osm.search_saved(*CENTRE)[0]), 1)


class ShippedFileTestCase(unittest.TestCase):
    def test_it_covers_the_campus(self):
        results, saved_on = osm.search_saved(*CENTRE)

        self.assertGreater(len(results), 0)
        self.assertRegex(saved_on, r"^\d{4}-\d{2}-\d{2}$")


if __name__ == "__main__":
    unittest.main()
