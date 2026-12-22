import re
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from app import create_app, osm
from app.models import Restaurant, db
from app.osm import OsmError, is_open_now, search_nearby

# 2026-11-12 is a Thursday.
THU_NOON = datetime(2026, 11, 12, 12, 0)
THU_2300 = datetime(2026, 11, 12, 23, 0)
FRI_0100 = datetime(2026, 11, 13, 1, 0)
SUN_NOON = datetime(2026, 11, 15, 12, 0)

HOME = {"latitude": 25.0, "longitude": 121.5, "accuracy": 10}
METRES_PER_DEGREE_LAT = 111195
NEAR = (25.0 + 300 / METRES_PER_DEGREE_LAT, 121.5)  # about 300 m north
FAR = (25.0 + 2000 / METRES_PER_DEGREE_LAT, 121.5)  # about 2 km north


def element(name, lat, lon, **tags):
    tags = {"amenity": "restaurant", **({"name": name} if name else {}), **tags}
    return {"type": "node", "id": 1, "lat": lat, "lon": lon, "tags": tags}


def result(name, coords=NEAR, **extra):
    return {
        "osm_id": "node/1",
        "name": name,
        "address": "",
        "category": "餐廳",
        "distance_m": 300,
        "distance_text": "約 300 公尺",
        "latitude": coords[0],
        "longitude": coords[1],
        "open_now": None,
        **extra,
    }


class OpeningHoursTestCase(unittest.TestCase):
    def test_missing_is_unknown(self):
        self.assertIsNone(is_open_now(None, THU_NOON))
        self.assertIsNone(is_open_now("", THU_NOON))

    def test_24_7(self):
        self.assertTrue(is_open_now("24/7", THU_2300))

    def test_simple_range(self):
        self.assertTrue(is_open_now("Mo-Su 09:00-18:00", THU_NOON))
        self.assertFalse(is_open_now("Mo-Su 09:00-18:00", THU_2300))

    def test_end_time_is_exclusive(self):
        self.assertFalse(is_open_now("Mo-Su 09:00-12:00", THU_NOON))

    def test_day_selector(self):
        self.assertTrue(is_open_now("Mo-Fr 09:00-18:00", THU_NOON))
        self.assertFalse(is_open_now("Mo-Fr 09:00-18:00", SUN_NOON))

    def test_several_rules_and_day_list(self):
        hours = "Mo-Fr 11:00-14:00; Sa,Su 10:00-20:00"
        self.assertTrue(is_open_now(hours, THU_NOON))
        self.assertTrue(is_open_now(hours, SUN_NOON))

    def test_several_ranges_in_a_day(self):
        hours = "Mo-Su 11:00-14:00,17:00-21:00"
        self.assertTrue(is_open_now(hours, THU_NOON))
        self.assertFalse(is_open_now(hours, datetime(2026, 11, 12, 15, 0)))

    def test_off_rule_overrides(self):
        self.assertFalse(is_open_now("Mo-Su 09:00-18:00; Th off", THU_NOON))

    def test_unlisted_day_is_closed(self):
        self.assertFalse(is_open_now("Mo-Tu 09:00-18:00", THU_NOON))

    def test_past_midnight(self):
        hours = "Mo-Su 18:00-02:00"
        self.assertTrue(is_open_now(hours, THU_2300))
        self.assertTrue(is_open_now(hours, FRI_0100))
        self.assertFalse(is_open_now(hours, THU_NOON))

    def test_day_range_wraps_around_the_week(self):
        self.assertTrue(is_open_now("Fr-Mo 10:00-20:00", SUN_NOON))
        self.assertFalse(is_open_now("Fr-Mo 10:00-20:00", THU_NOON))

    def test_unsupported_syntax_is_unknown(self):
        self.assertIsNone(is_open_now("Mo-Fr 09:00-18:00; PH off", THU_NOON))
        self.assertIsNone(is_open_now("sunrise-sunset", THU_NOON))


class SearchNearbyTestCase(unittest.TestCase):
    def search(self, elements, **kwargs):
        with patch.object(osm, "fetch_elements", return_value=elements):
            return search_nearby(25.0, 121.5, now=THU_NOON, **kwargs)

    def test_nearest_first_with_all_fields(self):
        results = self.search(
            [
                element("遠", 25.0100, 121.5),
                element(
                    "近", *NEAR, amenity="cafe",
                    **{"addr:city": "新竹市", "addr:street": "東門街", "addr:housenumber": "1號"},
                ),
            ]
        )

        self.assertEqual([r["name"] for r in results], ["近", "遠"])
        self.assertEqual(
            set(results[0]),
            {"osm_id", "name", "address", "category", "distance_m", "distance_text",
             "latitude", "longitude", "open_now"},
        )
        self.assertEqual(results[0]["address"], "新竹市東門街1號")
        self.assertEqual(results[0]["category"], "咖啡廳")
        self.assertEqual(results[0]["distance_text"], "約 300 公尺")
        self.assertAlmostEqual(results[0]["distance_m"], 300, delta=2)

    def test_skips_unnamed_and_too_far(self):
        results = self.search([element(None, *NEAR), element("太遠", 25.1, 121.5)])

        self.assertEqual(results, [])

    def test_way_uses_its_center(self):
        way = {"type": "way", "id": 2, "center": {"lat": NEAR[0], "lon": NEAR[1]},
               "tags": {"name": "大樓餐廳", "amenity": "restaurant"}}

        self.assertEqual(self.search([way])[0]["name"], "大樓餐廳")

    def test_open_now_filter(self):
        elements = [
            element("營業", *NEAR, opening_hours="Mo-Su 09:00-18:00"),
            element("打烊", NEAR[0] + 0.0001, NEAR[1], opening_hours="Mo-Su 18:00-23:00"),
            element("未知", NEAR[0] + 0.0002, NEAR[1]),
        ]

        everything = self.search(elements)
        only_open = self.search(elements, open_now_only=True)

        self.assertEqual(
            {r["name"]: r["open_now"] for r in everything},
            {"營業": True, "打烊": False, "未知": None},
        )
        self.assertEqual([r["name"] for r in only_open], ["營業"])


class FetchTestCase(unittest.TestCase):
    def test_query_names_the_radius_and_the_place_types(self):
        query = osm.build_query(25.0, 121.5, 1500)

        self.assertIn("around:1500,25.000000,121.500000", query)
        for kind in ["restaurant", "cafe", "fast_food"]:
            self.assertIn(kind, query)

    def test_reads_the_elements(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"elements": [{"id": 1}]}'

        with patch.object(osm, "urlopen", return_value=response):
            self.assertEqual(osm.fetch_elements(25.0, 121.5), [{"id": 1}])

    def test_next_server_steps_in_when_the_first_one_fails(self):
        good = MagicMock()
        good.__enter__.return_value.read.return_value = b'{"elements": [{"id": 7}]}'
        busy = HTTPError(osm.OVERPASS_URLS[0], 429, "Too Many Requests", {}, None)

        with patch.object(osm, "urlopen", side_effect=[busy, good]) as mocked:
            elements = osm.fetch_elements(25.0, 121.5)

        self.assertEqual(elements, [{"id": 7}])
        urls = [call.args[0].full_url for call in mocked.call_args_list]
        self.assertEqual(urls, list(osm.OVERPASS_URLS[:2]))

    def test_error_names_each_server_and_what_went_wrong_but_not_the_position(self):
        errors = [
            HTTPError(osm.OVERPASS_URLS[0], 429, "Too Many Requests", {}, None),
            TimeoutError(),
            HTTPError(osm.OVERPASS_URLS[2], 504, "Gateway Timeout", {}, None),
        ]

        with patch.object(osm, "urlopen", side_effect=errors):
            with self.assertRaises(OsmError) as caught:
                osm.fetch_elements(25.033123, 121.565456)

        message = str(caught.exception)
        self.assertIn("overpass-api.de: HTTP 429", message)
        self.assertIn("overpass.private.coffee: TimeoutError", message)
        self.assertIn("maps.mail.ru: HTTP 504", message)
        self.assertNotIn("25.033", message)
        self.assertNotIn("121.565", message)

    def test_an_error_note_in_a_200_answer_counts_as_a_failure(self):
        note = MagicMock()
        note.__enter__.return_value.read.return_value = (
            b'{"elements": [], "remark": "runtime error: Query timed out"}'
        )

        with patch.object(osm, "urlopen", return_value=note) as mocked:
            with self.assertRaises(OsmError):
                osm.fetch_elements(25.0, 121.5)

        self.assertEqual(mocked.call_count, len(osm.OVERPASS_URLS))

    def test_network_and_format_errors_become_osm_error(self):
        bad_answer = MagicMock()
        bad_answer.__enter__.return_value.read.return_value = b"<html>busy</html>"
        not_an_object = MagicMock()
        not_an_object.__enter__.return_value.read.return_value = b"[1, 2]"
        cases = [
            {"side_effect": URLError("no network")},
            {"side_effect": TimeoutError()},
            {"return_value": bad_answer},
            {"return_value": not_an_object},
        ]
        for case in cases:
            with self.subTest(case=case):
                with patch.object(osm, "urlopen", **case):
                    with self.assertRaises(OsmError):
                        osm.fetch_elements(25.0, 121.5)


class NearbyPageTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.alice = self.logged_in_client("alice")
        self.bob = self.logged_in_client("bob")

    def logged_in_client(self, username):
        client = self.app.test_client()
        data = {"username": username, "password": "pw"}
        client.post("/register", data=data)
        client.post("/login", data=data)
        return client

    def search(self, client=None, query="", results=None, side_effect=None):
        with patch("app.nearby.search_nearby", return_value=results or [],
                   side_effect=side_effect) as mocked:
            response = (client or self.alice).get("/nearby/search" + query)
        return response, mocked

    def add(self, client=None, **body):
        body = {"name": "拉麵店", "address": "新竹市東門街", "category": "餐廳",
                "latitude": NEAR[0], "longitude": NEAR[1], **body}
        return (client or self.alice).post("/nearby/add", json=body)

    def mine(self):
        with self.app.app_context():
            return db.session.scalars(db.select(Restaurant)).all()

    # ---- access and page ----

    def test_everything_requires_login(self):
        anonymous = self.app.test_client()
        for method, path in [("get", "/nearby/"), ("get", "/nearby/search"), ("post", "/nearby/add")]:
            with self.subTest(path=path):
                response = getattr(anonymous, method)(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_page_renders(self):
        html = self.alice.get("/nearby/").get_data(as_text=True)

        self.assertIn('id="nearby-search"', html)
        self.assertIn('data-search-url="/nearby/search"', html)
        self.assertIn('data-add-url="/nearby/add"', html)
        self.assertIn("nearby.js", html)
        self.assertIn("OpenStreetMap", html)
        self.assertIn("1.5 公里", html)

    def test_script_is_served(self):
        response = self.alice.get("/static/nearby.js")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"nearby-search", response.data)
        response.close()

    # ---- search ----

    def test_search_needs_the_location(self):
        response, mocked = self.search()

        self.assertEqual(response.status_code, 400)
        self.assertIn("位置", response.get_json()["error"])
        mocked.assert_not_called()

    def test_search_uses_the_location_in_the_session(self):
        self.alice.post("/location", json=HOME)

        response, mocked = self.search(results=[result("拉麵店")])

        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual((data["radius_m"], data["count"]), (1500, 1))
        self.assertEqual(data["restaurants"][0]["name"], "拉麵店")
        args = mocked.call_args.args
        self.assertEqual(args, (25.0, 121.5, 1500, False))

    def test_open_now_flag_is_passed_on(self):
        self.alice.post("/location", json=HOME)

        _, mocked = self.search(query="?open_now=1")

        self.assertTrue(mocked.call_args.args[3])

    def test_search_marks_restaurants_already_in_my_list(self):
        self.alice.post("/location", json=HOME)
        self.add(name="拉麵店")

        response, _ = self.search(results=[result("拉麵店"), result("牛肉麵")])

        flags = {r["name"]: r["already_added"] for r in response.get_json()["restaurants"]}
        self.assertEqual(flags, {"拉麵店": True, "牛肉麵": False})

    def test_search_failure_returns_502(self):
        self.alice.post("/location", json=HOME)

        response, _ = self.search(side_effect=OsmError("URLError"))

        self.assertEqual(response.status_code, 502)
        self.assertIn("error", response.get_json())

    # ---- add ----

    def test_add_creates_a_private_restaurant(self):
        response = self.add()

        self.assertEqual(response.get_json(), {"ok": True, "added": True})
        (restaurant,) = self.mine()
        self.assertEqual(restaurant.name, "拉麵店")
        self.assertEqual(restaurant.address, "新竹市東門街")
        self.assertEqual(restaurant.category, "餐廳")
        self.assertAlmostEqual(restaurant.latitude, NEAR[0])
        self.assertAlmostEqual(restaurant.longitude, NEAR[1])
        self.assertFalse(restaurant.is_public)
        self.assertIn("拉麵店", self.alice.get("/restaurants/").get_data(as_text=True))
        self.assertNotIn("拉麵店", self.bob.get("/restaurants/").get_data(as_text=True))

    def test_adding_the_same_place_twice_keeps_one(self):
        self.add()
        response = self.add()

        self.assertEqual(response.get_json(), {"ok": True, "added": False})
        self.assertEqual(len(self.mine()), 1)

    def test_same_name_far_away_is_a_different_restaurant(self):
        self.add()
        response = self.add(latitude=FAR[0], longitude=FAR[1])

        self.assertEqual(response.get_json(), {"ok": True, "added": True})
        self.assertEqual(len(self.mine()), 2)

    def test_same_name_without_coordinates_counts_as_already_saved(self):
        self.alice.post(
            "/restaurants/new", data={"name": "拉麵店", "address": "測試路 1 號"}
        )

        response = self.add()

        self.assertEqual(response.get_json(), {"ok": True, "added": False})

    def test_each_user_has_their_own_list(self):
        self.add(self.alice)
        response = self.add(self.bob)

        self.assertEqual(response.get_json(), {"ok": True, "added": True})
        self.assertEqual(len(self.mine()), 2)

    def test_long_texts_are_cut_to_the_allowed_length(self):
        self.add(name="店" * 80, address="路" * 300, category="類" * 50)

        (restaurant,) = self.mine()
        self.assertEqual(len(restaurant.name), 50)
        self.assertEqual(len(restaurant.address), 200)
        self.assertEqual(len(restaurant.category), 30)

    def test_invalid_restaurants_are_rejected(self):
        bad = [
            {"name": ""},
            {"name": "   "},
            {"name": 5},
            {"latitude": 91},
            {"latitude": -91},
            {"longitude": 181},
            {"longitude": "121"},
            {"latitude": True},
            {"latitude": None},
        ]
        for change in bad:
            with self.subTest(change=change):
                self.assertEqual(self.add(**change).status_code, 400)
        for body in [[1, 2], "x"]:
            with self.subTest(body=body):
                self.assertEqual(self.alice.post("/nearby/add", json=body).status_code, 400)
        self.assertEqual(
            self.alice.post("/nearby/add", data="x", content_type="text/plain").status_code, 400
        )
        self.assertEqual(self.mine(), [])

    def test_add_needs_the_csrf_token(self):
        # Turn CSRF checking on after the setup requests, which send no token.
        self.app.config["WTF_CSRF_ENABLED"] = True
        page = self.alice.get("/nearby/").get_data(as_text=True)
        token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        body = {"name": "拉麵店", "latitude": NEAR[0], "longitude": NEAR[1]}

        blocked = self.alice.post("/nearby/add", json=body)

        self.assertNotEqual(blocked.status_code, 200)
        self.assertEqual(self.mine(), [])
        allowed = self.alice.post("/nearby/add", json=body, headers={"X-CSRFToken": token})
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(len(self.mine()), 1)


if __name__ == "__main__":
    unittest.main()
