import re
import unittest

import sqlalchemy as sa

from app import create_app
from app.models import Restaurant, User, db

TITLE = re.compile(r'<h2><a href="/restaurants/\d+">([^<]+)</a></h2>')


class BrowseTestCase(unittest.TestCase):
    """Categories, sorting, previews and guests on the restaurant list."""

    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.alice = self.app.test_client()
        self.alice.post("/register", data={"username": "alice", "password": "password1"})
        self.guest = self.app.test_client()

    def add(self, name, **extra):
        data = {"name": name, "address": "測試路", "visibility": "public", **extra}
        self.alice.post("/restaurants/new", data=data)
        with self.app.app_context():
            return db.session.scalar(db.select(Restaurant.id).filter_by(name=name))

    def html(self, client=None, **params):
        response = (client or self.alice).get("/restaurants/", query_string=params)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def names(self, client=None, **params):
        return TITLE.findall(self.html(client, **params))

    # ---- categories ----

    def test_category_filters_by_the_exact_name(self):
        self.add("甲", category="拉麵")
        self.add("乙", category="日式拉麵")
        self.add("丙")

        self.assertEqual(self.names(category="拉麵"), ["甲"])
        self.assertEqual(self.names(category="拉麵", q="乙"), [])
        self.assertEqual(self.names(category="火鍋"), [])

    def test_chips_are_most_common_first_and_mark_the_active_one(self):
        self.add("甲", category="咖啡")
        self.add("乙", category="拉麵")
        self.add("丙", category="拉麵")

        html = self.html(category="咖啡")
        chips = re.findall(r'<a class="chip"[^>]*>([^<]+)</a>', html)
        self.assertEqual(chips, ["全部", "拉麵", "咖啡"])
        self.assertRegex(html, r'<a class="chip"[^>]*aria-current="true">咖啡</a>')

    def test_chips_do_not_reveal_private_categories(self):
        self.add("私", visibility="private", category="秘密")

        self.assertNotIn("秘密", self.html(self.guest, scope="public"))

    def test_form_suggests_categories(self):
        self.add("甲", category="拉麵")

        html = self.alice.get("/restaurants/new").get_data(as_text=True)
        self.assertIn('<option value="拉麵">', html)

    # ---- sorting ----

    def test_sort_by_rating_puts_unrated_last(self):
        self.add("三星", stars="3")
        self.add("五星", stars="5")
        self.add("沒評分")

        self.assertEqual(self.names(), ["沒評分", "五星", "三星"])
        self.assertEqual(self.names(sort="rating"), ["五星", "三星", "沒評分"])
        self.assertEqual(self.names(sort="bogus"), ["沒評分", "五星", "三星"])

    def test_sort_by_distance_puts_unknown_places_last(self):
        self.add("近", latitude="24.80", longitude="121.0")
        self.add("遠", latitude="24.90", longitude="121.0")
        self.add("沒座標")
        position = {"latitude": 24.79, "longitude": 121.0, "accuracy": 5}
        self.assertEqual(self.alice.post("/location", json=position).status_code, 204)

        self.assertEqual(self.names(sort="distance"), ["近", "遠", "沒座標"])
        self.assertIn("距離約 1.1 公里", self.html(sort="distance"))

    def test_sort_by_distance_without_a_position_explains(self):
        self.add("甲")

        self.assertIn("無法取得你的位置", self.html(sort="distance"))
        self.assertEqual(self.names(sort="distance"), ["甲"])

    def test_buttons_return_to_the_filtered_list(self):
        rid = self.add("甲", category="拉麵")

        self.assertIn(
            '<input type="hidden" name="sort" value="rating">', self.html(sort="rating")
        )
        response = self.alice.post(
            f"/restaurants/{rid}/favorite",
            data={"scope": "public", "category": "拉麵", "sort": "rating"},
        )
        self.assertIn("sort=rating", response.location)
        self.assertIn("category=", response.location)

    # ---- previews ----

    def test_preview_has_the_full_menu_and_latest_reviews(self):
        rid = self.add("甲", item_name=["一", "二", "三", "第四道"], item_price=["1"] * 4)
        for n in range(4):
            client = self.app.test_client()
            client.post("/register", data={"username": f"user{n}", "password": "password1"})
            client.post(
                f"/restaurants/{rid}/review",
                data={"stars": "4", "review_comment": f"評語{n}"},
            )

        preview = re.search(r'<details class="preview">.*?</details>', self.html(), re.S)[0]
        self.assertIn("第四道", preview)
        self.assertEqual(re.findall(r"評語\d", preview), ["評語3", "評語2", "評語1"])

    def test_no_preview_when_there_is_nothing_more_to_see(self):
        self.add("甲", item_name=["一"], item_price=["1"])

        self.assertNotIn('class="preview"', self.html())

    def test_more_cards_do_not_need_more_queries(self):
        def queries(path):
            count = 0

            def tick(*args):
                nonlocal count
                count += 1

            with self.app.app_context():
                engine = db.engine
            sa.event.listen(engine, "before_cursor_execute", tick)
            self.alice.get(path)
            sa.event.remove(engine, "before_cursor_execute", tick)
            return count

        paths = ["/restaurants/?scope=public", "/home", "/users/1"]
        extra = {"stars": "4", "item_name": ["一"], "item_price": ["1"]}
        self.add("甲", **extra)
        before = [queries(path) for path in paths]
        for name in "乙丙丁":
            self.add(name, **extra)
        self.assertEqual([queries(path) for path in paths], before)

    # ---- guests ----

    def test_guest_sees_public_restaurants_only(self):
        self.add("公開店", stars="5", review_comment="好吃")
        self.add("私人店", visibility="private")
        self.add("好友店", visibility="friends")

        self.assertEqual(self.names(self.guest, scope="public"), ["公開店"])
        for scope in ("mine", "favorites", "friends", ""):
            with self.subTest(scope=scope):
                response = self.guest.get(f"/restaurants/?scope={scope}")
                self.assertEqual(response.location, "/login")

    def test_guest_pages_offer_no_changes(self):
        rid = self.add("公開店")

        for path in ["/restaurants/?scope=public", f"/restaurants/{rid}"]:
            with self.subTest(path=path):
                html = self.guest.get(path).get_data(as_text=True)
                # The language switch is the only form that changes anything.
                self.assertEqual(re.findall(r'method="post"\s+action="([^"]+)"', html), ["/language"])
                self.assertIn('href="/register"', html)

    def test_guest_cannot_change_anything(self):
        rid = self.add("公開店")

        for action in ("favorite", "review", "save", "share", "delete", "swipe"):
            with self.subTest(action=action):
                response = self.guest.post(f"/restaurants/{rid}/{action}", data={"stars": "1"})
                self.assertEqual(response.location, "/login")
        self.assertEqual(self.guest.get("/restaurants/pick?scope=public").location, "/login")

    def test_login_page_links_to_the_public_list(self):
        html = self.guest.get("/login").get_data(as_text=True)

        self.assertIn('href="/restaurants/?scope=public"', html)

    def test_guest_pages_have_no_chinese_in_english(self):
        rid = self.add("Noodles", address="Main St", category="Ramen", stars="4")
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(User.username)), "alice")
        self.guest.post("/language", data={"language": "en"})

        for path in ["/restaurants/?scope=public&sort=distance", f"/restaurants/{rid}"]:
            with self.subTest(path=path):
                html = self.guest.get(path).get_data(as_text=True)
                html = html.replace(">中文</button>", "").replace('content="美食地圖"', "")
                self.assertEqual(re.findall(r"[\u4e00-\u9fff]+", html), [])


if __name__ == "__main__":
    unittest.main()
