import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import create_app
from app.models import Restaurant, db

# alice = 1, bob = 2, carol = 3, dave = 4, eve = 5
USERS = ("alice", "bob", "carol", "dave", "eve")
ALICE, BOB, CAROL, DAVE, EVE = range(1, 6)


class FriendsTestCase(unittest.TestCase):
    """alice and bob are friends, and so are alice and eve.
    carol follows alice but alice does not follow back; dave is a stranger."""

    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.clients = {}
        for name in USERS:
            client = self.app.test_client()
            data = {"username": name, "password": "pw"}
            client.post("/register", data=data)
            client.post("/login", data=data)
            self.clients[name] = client
        self.follow("alice", BOB)
        self.follow("bob", ALICE)
        self.follow("alice", EVE)
        self.follow("eve", ALICE)
        self.follow("carol", ALICE)

    def follow(self, who, user_id):
        self.clients[who].post(f"/users/{user_id}/follow")

    def unfollow(self, who, user_id):
        self.clients[who].post(f"/users/{user_id}/unfollow")

    def add(self, who, name, visibility="private", **extra):
        data = {"name": name, "visibility": visibility, **extra}
        self.clients[who].post("/restaurants/new", data=data)
        with self.app.app_context():
            return db.session.scalar(
                db.select(Restaurant.id).where(Restaurant.name == name)
            )

    def row(self, restaurant_id):
        with self.app.app_context():
            return db.session.get(Restaurant, restaurant_id)

    def text(self, who, path):
        response = self.clients[who].get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def status(self, who, path, method="get"):
        return getattr(self.clients[who], method)(path).status_code


class VisibilityFormTests(FriendsTestCase):
    def test_new_restaurant_can_be_friends_only(self):
        rid = self.add("alice", "好友店", "friends")
        row = self.row(rid)
        self.assertFalse(row.is_public)
        self.assertTrue(row.friends_only)
        self.assertEqual(row.visibility, "friends")

    def test_each_visibility_round_trips(self):
        for value in ("private", "friends", "public"):
            with self.subTest(value=value):
                rid = self.add("alice", f"店-{value}", value)
                self.assertEqual(self.row(rid).visibility, value)

    def test_old_is_public_checkbox_still_works(self):
        rid = self.add("alice", "舊表單", visibility="", is_public="on")
        self.assertEqual(self.row(rid).visibility, "public")
        rid = self.add("alice", "舊表單私人", visibility="")
        self.assertEqual(self.row(rid).visibility, "private")

    def test_invalid_visibility_is_rejected(self):
        response = self.clients["alice"].post(
            "/restaurants/new",
            data={"name": "壞店", "visibility": "everyone"},
            follow_redirects=True,
        )
        self.assertIn("可見範圍不正確", response.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.session.scalars(db.select(Restaurant)).all(), [])

    def test_edit_page_prefills_and_changes_visibility(self):
        rid = self.add("alice", "好友店", "friends")
        html = self.text("alice", f"/restaurants/{rid}/edit")
        self.assertRegex(html, r'value="friends"\s+checked')

        self.clients["alice"].post(
            f"/restaurants/{rid}/edit", data={"name": "好友店", "visibility": "public"}
        )
        row = self.row(rid)
        self.assertEqual(row.visibility, "public")
        # Public must not leave friends_only behind.
        self.assertFalse(row.friends_only)

    def test_owner_sees_friends_badge(self):
        self.add("alice", "好友店", "friends")
        self.assertIn("好友可見", self.text("alice", "/restaurants/?scope=mine"))


class FriendsOnlyAccessTests(FriendsTestCase):
    def setUp(self):
        super().setUp()
        self.rid = self.add("alice", "阿麗好友店", "friends")

    def test_friend_can_see_detail(self):
        self.assertIn("阿麗好友店", self.text("bob", f"/restaurants/{self.rid}"))

    def test_others_cannot_see_detail(self):
        # carol follows alice one way, dave is a stranger.
        for who in ("carol", "dave"):
            with self.subTest(who=who):
                self.assertEqual(self.status(who, f"/restaurants/{self.rid}"), 404)

    def test_owner_following_someone_one_way_is_not_enough(self):
        self.follow("alice", DAVE)  # dave does not follow back
        self.assertEqual(self.status("dave", f"/restaurants/{self.rid}"), 404)

    def test_others_cannot_favorite_or_review(self):
        for who in ("carol", "dave"):
            with self.subTest(who=who):
                client = self.clients[who]
                self.assertEqual(
                    client.post(f"/restaurants/{self.rid}/favorite").status_code, 404
                )
                response = client.post(
                    f"/restaurants/{self.rid}/review", data={"stars": "5"}
                )
                self.assertEqual(response.status_code, 404)

    def test_friend_can_review(self):
        self.clients["bob"].post(f"/restaurants/{self.rid}/review", data={"stars": "4"})
        with self.app.app_context():
            reviews = db.session.get(Restaurant, self.rid).reviews
            self.assertEqual([(r.user_id, r.stars) for r in reviews], [(BOB, 4)])

    def test_not_in_public_list(self):
        for who in ("bob", "carol", "dave"):
            with self.subTest(who=who):
                html = self.text(who, "/restaurants/?scope=public")
                self.assertNotIn("阿麗好友店", html)

    def test_cannot_be_saved_as_copy_even_by_friend(self):
        response = self.clients["bob"].post(f"/restaurants/{self.rid}/save")
        self.assertEqual(response.status_code, 404)
        html = self.text("bob", f"/restaurants/{self.rid}")
        self.assertNotIn("存入我的清單", html)

    def test_private_restaurant_stays_hidden_from_friends(self):
        rid = self.add("alice", "阿麗私房店", "private")
        self.assertEqual(self.status("bob", f"/restaurants/{rid}"), 404)

    def test_unfollow_removes_access(self):
        self.clients["bob"].post(f"/restaurants/{self.rid}/favorite")
        self.assertIn("阿麗好友店", self.text("bob", "/restaurants/?scope=favorites"))

        # Either side ending the follow ends the friendship.
        self.unfollow("alice", BOB)

        self.assertEqual(self.status("bob", f"/restaurants/{self.rid}"), 404)
        self.assertNotIn("阿麗好友店", self.text("bob", "/restaurants/?scope=favorites"))
        self.assertNotIn("阿麗好友店", self.text("bob", "/home"))

    def test_making_it_private_removes_access(self):
        self.clients["alice"].post(
            f"/restaurants/{self.rid}/share", data={"visibility": "private"}
        )
        self.assertEqual(self.status("bob", f"/restaurants/{self.rid}"), 404)

    def test_home_recommends_it_to_friends_only(self):
        # It is the only restaurant, so a friend's home page always picks it.
        html = self.text("bob", "/home")
        self.assertIn("阿麗好友店", html)
        self.assertIn("好友的餐廳", html)
        for who in ("carol", "dave"):
            with self.subTest(who=who):
                self.assertNotIn("阿麗好友店", self.text(who, "/home"))

    def test_mine_and_pick_of_others_never_include_it(self):
        for who in ("bob", "carol", "dave"):
            for scope in ("mine", "public", "favorites"):
                with self.subTest(who=who, scope=scope):
                    html = self.text(
                        who, f"/restaurants/pick?scope={scope}&draw=1&count=5"
                    )
                    self.assertNotIn("阿麗好友店", html)


class ShareButtonTests(FriendsTestCase):
    def setUp(self):
        super().setUp()
        self.rid = self.add("alice", "店")

    def share(self, who="alice", **data):
        return self.clients[who].post(f"/restaurants/{self.rid}/share", data=data)

    def test_set_each_visibility(self):
        for value in ("friends", "public", "private", "friends"):
            with self.subTest(value=value):
                self.share(visibility=value)
                self.assertEqual(self.row(self.rid).visibility, value)

    def test_without_value_toggles_public_like_before(self):
        self.share(visibility="friends")
        self.share()
        self.assertEqual(self.row(self.rid).visibility, "public")
        self.share()
        self.assertEqual(self.row(self.rid).visibility, "private")

    def test_invalid_value_is_400(self):
        self.assertEqual(self.share(visibility="all").status_code, 400)
        self.assertEqual(self.row(self.rid).visibility, "private")

    def test_non_owner_cannot_change(self):
        self.assertEqual(self.share("bob", visibility="public").status_code, 403)
        self.assertEqual(self.row(self.rid).visibility, "private")

    def test_buttons_offer_the_other_two_states(self):
        html = self.text("alice", "/restaurants/?scope=mine")
        self.assertIn('value="friends">設為好友可見', html)
        self.assertIn('value="public">公開', html)
        self.assertNotIn('value="private">設為私人', html)


class TogetherTests(FriendsTestCase):
    def setUp(self):
        super().setUp()
        self.add("alice", "阿麗私房店", "private")
        self.add("bob", "阿寶公開店", "public", price_level="1")
        self.add("bob", "阿寶好友店", "friends", price_level="2")
        self.add("bob", "阿寶私房店", "private")
        self.add("eve", "小伊好友店", "friends")
        self.add("carol", "卡蘿好友店", "friends")
        self.add("carol", "卡蘿公開店", "public")
        self.add("dave", "大衛好友店", "friends")

    def names(self, html):
        everything = (
            "阿麗私房店 阿寶公開店 阿寶好友店 阿寶私房店 小伊好友店 "
            "卡蘿好友店 卡蘿公開店 大衛好友店"
        ).split()
        return {name for name in everything if name in html}

    def test_merged_list_with_one_friend(self):
        html = self.text("alice", "/restaurants/?scope=friends&friend=2")
        self.assertEqual(self.names(html), {"阿麗私房店", "阿寶公開店", "阿寶好友店"})
        # Whose restaurant each card is.
        self.assertIn("分享者：bob", html)
        self.assertIn("我的餐廳", html)

    def test_merged_list_with_several_friends(self):
        html = self.text("alice", "/restaurants/?scope=friends&friend=2&friend=5")
        self.assertEqual(
            self.names(html), {"阿麗私房店", "阿寶公開店", "阿寶好友店", "小伊好友店"}
        )

    def test_checkboxes_list_friends_and_keep_choice(self):
        html = self.text("alice", "/restaurants/?scope=friends&friend=5")
        self.assertRegex(html, r'name="friend" value="5"\s+checked')
        self.assertRegex(html, r'name="friend" value="2"\s+>')
        # carol only follows alice one way, so she is not offered.
        self.assertNotIn('name="friend" value="3"', html)

    def test_no_friend_chosen_shows_only_mine(self):
        html = self.text("alice", "/restaurants/?scope=friends")
        self.assertEqual(self.names(html), {"阿麗私房店"})
        self.assertIn("還沒有勾選好友", html)

    def test_forged_friend_ids_are_ignored(self):
        # carol (one-way follower), dave (stranger) and a user that does not exist.
        html = self.text(
            "alice", "/restaurants/?scope=friends&friend=3&friend=4&friend=99&friend=x"
        )
        self.assertEqual(self.names(html), {"阿麗私房店"})

    def test_stranger_cannot_use_friend_ids_to_see_bobs_friends_only(self):
        html = self.text("dave", "/restaurants/?scope=friends&friend=2&friend=1")
        self.assertEqual(self.names(html), {"大衛好友店"})

    def test_unfriended_id_is_ignored(self):
        self.unfollow("bob", ALICE)
        html = self.text("alice", "/restaurants/?scope=friends&friend=2")
        self.assertEqual(self.names(html), {"阿麗私房店"})

    def test_search_inside_merged_list(self):
        html = self.text("alice", "/restaurants/?scope=friends&friend=2&q=好友")
        self.assertEqual(self.names(html), {"阿寶好友店"})

    def test_pick_button_carries_the_chosen_friends(self):
        html = self.text("alice", "/restaurants/?scope=friends&friend=2&friend=5")
        link = re.search(r'href="(/restaurants/pick[^"]*)"', html).group(1)
        link = link.replace("&amp;", "&")
        self.assertIn("scope=friends", link)
        self.assertIn("friend=2", link)
        self.assertIn("friend=5", link)

        page = self.text("alice", link)
        self.assertRegex(page, r'<option value="friends"\s+selected')
        self.assertRegex(page, r'name="friend" value="2"\s+checked')
        self.assertRegex(page, r'name="friend" value="5"\s+checked')

    def test_pick_button_drops_forged_ids(self):
        html = self.text("alice", "/restaurants/?scope=friends&friend=3")
        self.assertIn('href="/restaurants/pick?scope=friends"', html)

    def test_draw_from_merged_list(self):
        # Asking for 5 returns every candidate, since only 3 match.
        html = self.text(
            "alice", "/restaurants/pick?scope=friends&friend=2&draw=1&count=5"
        )
        self.assertEqual(self.names(html), {"阿麗私房店", "阿寶公開店", "阿寶好友店"})
        self.assertIn("符合條件的餐廳共 3 間", html)
        self.assertIn("分享者：bob", html)

    def test_draw_keeps_price_filter(self):
        html = self.text(
            "alice", "/restaurants/pick?scope=friends&friend=2&draw=1&count=5&price=1"
        )
        # 阿麗私房店 has no price level, so it stays a candidate.
        self.assertEqual(self.names(html), {"阿麗私房店", "阿寶公開店"})

    def test_draw_avoids_last_pick(self):
        with self.app.app_context():
            ids = {
                r.name: r.id for r in db.session.scalars(db.select(Restaurant))
            }
        last = f"&last={ids['阿麗私房店']}&last={ids['阿寶公開店']}"
        for _ in range(5):
            html = self.text(
                "alice", f"/restaurants/pick?scope=friends&friend=2&draw=1{last}"
            )
            self.assertEqual(self.names(html), {"阿寶好友店"})

    def test_draw_ignores_forged_ids(self):
        html = self.text(
            "alice", "/restaurants/pick?scope=friends&friend=3&friend=4&draw=1&count=5"
        )
        self.assertEqual(self.names(html), {"阿麗私房店"})

    def test_draw_without_chosen_friends_says_so(self):
        html = self.text("alice", "/restaurants/pick?scope=friends&draw=1&count=5")
        self.assertEqual(self.names(html), {"阿麗私房店"})
        self.assertIn("沒有勾選好友", html)

    def test_action_on_merged_list_returns_with_friends(self):
        with self.app.app_context():
            rid = db.session.scalar(
                db.select(Restaurant.id).where(Restaurant.name == "阿寶好友店")
            )
        response = self.clients["alice"].post(
            f"/restaurants/{rid}/favorite", data={"scope": "friends", "friend": "2"}
        )
        self.assertIn("scope=friends", response.headers["Location"])
        self.assertIn("friend=2", response.headers["Location"])


class SchemaUpgradeTests(unittest.TestCase):
    """A database made before friends_only existed keeps its old meaning."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "old.db"
        self.apps = []

    def tearDown(self):
        self.close_connections()
        self.tmp.cleanup()

    def close_connections(self):
        for app in self.apps:
            with app.app_context():
                db.engine.dispose()

    def make_app(self):
        app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.path}",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.apps.append(app)
        return app

    def login(self, app, name):
        client = app.test_client()
        client.post("/login", data={"username": name, "password": "pw"})
        return client

    def test_old_rows_keep_private_and_public(self):
        app = self.make_app()
        for name in ("alice", "bob"):
            app.test_client().post("/register", data={"username": name, "password": "pw"})
        alice = self.login(app, "alice")
        bob = self.login(app, "bob")
        alice.post("/restaurants/new", data={"name": "老公開店", "is_public": "on"})
        alice.post("/restaurants/new", data={"name": "老私房店"})
        # Make them friends, to show old private rows do not become friends-only.
        alice.post("/users/2/follow")
        bob.post("/users/1/follow")
        self.close_connections()

        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE restaurant DROP COLUMN friends_only")
            conn.commit()

        app = self.make_app()
        with closing(sqlite3.connect(self.path)) as conn:
            columns = [row[1] for row in conn.execute('PRAGMA table_info("restaurant")')]
            values = conn.execute("SELECT friends_only FROM restaurant").fetchall()
        self.assertIn("friends_only", columns)
        self.assertEqual(values, [(None,), (None,)])

        with app.app_context():
            rows = {r.name: r for r in db.session.scalars(db.select(Restaurant))}
            self.assertEqual(rows["老公開店"].visibility, "public")
            self.assertEqual(rows["老私房店"].visibility, "private")

        bob = self.login(app, "bob")
        public_html = bob.get("/restaurants/?scope=public").get_data(as_text=True)
        self.assertIn("老公開店", public_html)
        together = bob.get("/restaurants/?scope=friends&friend=1").get_data(as_text=True)
        self.assertIn("老公開店", together)
        self.assertNotIn("老私房店", together)
        private_id = rows["老私房店"].id
        self.assertEqual(bob.get(f"/restaurants/{private_id}").status_code, 404)

        alice = self.login(app, "alice")
        alice.post(f"/restaurants/{private_id}/share", data={"visibility": "friends"})
        self.assertEqual(bob.get(f"/restaurants/{private_id}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
