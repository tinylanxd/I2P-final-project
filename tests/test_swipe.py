import re
import unittest

from sqlalchemy.exc import IntegrityError

from app import create_app
from app.models import Dislike, Favorite, Friendship, Restaurant, User, db


class SwipeTestCase(unittest.TestCase):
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
        data = {"username": username, "password": "password1"}
        client.post("/register", data=data)
        client.post("/login", data=data)
        return client

    def add(self, client, name, **extra):
        return client.post(
            "/restaurants/new",
            data={"name": name, "address": "測試路 1 號", **extra},
            follow_redirects=True,
        )

    def restaurant(self, name):
        with self.app.app_context():
            return db.session.scalar(db.select(Restaurant).filter_by(name=name))

    def swipe(self, client, name, direction="like"):
        return client.post(
            f"/restaurants/{self.restaurant(name).id}/swipe",
            json={"direction": direction},
        )

    def count(self, model, **filters):
        with self.app.app_context():
            return len(db.session.scalars(db.select(model).filter_by(**filters)).all())

    def home(self, client):
        return client.get("/home").get_data(as_text=True)

    def make_friends(self):
        with self.app.app_context():
            alice_id = db.session.scalar(db.select(User.id).filter_by(username="alice"))
            bob_id = db.session.scalar(db.select(User.id).filter_by(username="bob"))
            db.session.add(Friendship.of(alice_id, bob_id))
            db.session.commit()

    # ---- like (swipe right) ----

    def test_like_saves_a_private_copy_of_a_public_restaurant(self):
        self.add(self.bob, "公開店", is_public="on", price_level="2")
        source_id = self.restaurant("公開店").id

        response = self.swipe(self.alice, "公開店")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"ok": True, "saved": True, "friends_only": False})
        with self.app.app_context():
            copy = db.session.scalar(db.select(Restaurant).filter_by(source_id=source_id))
            self.assertEqual(copy.owner.username, "alice")
            self.assertFalse(copy.is_public)
            self.assertEqual(copy.price_level, 2)

    def test_like_twice_keeps_one_copy(self):
        self.add(self.bob, "公開店", is_public="on")
        source_id = self.restaurant("公開店").id

        self.swipe(self.alice, "公開店")
        response = self.swipe(self.alice, "公開店")

        self.assertEqual(response.get_json(), {"ok": True, "saved": False, "friends_only": False})
        self.assertEqual(self.count(Restaurant, source_id=source_id), 1)

    def test_like_of_own_restaurant_changes_nothing(self):
        self.add(self.alice, "我的店")

        response = self.swipe(self.alice, "我的店")

        self.assertEqual(response.get_json(), {"ok": True, "saved": False, "friends_only": False})
        self.assertEqual(self.count(Restaurant), 1)

    def test_like_of_a_friends_only_restaurant_adds_a_favorite_not_a_copy(self):
        self.make_friends()
        self.add(self.bob, "好友店", visibility="friends")
        source_id = self.restaurant("好友店").id

        response = self.swipe(self.alice, "好友店")
        self.swipe(self.alice, "好友店")

        self.assertEqual(
            response.get_json(), {"ok": True, "saved": False, "friends_only": True}
        )
        self.assertEqual(self.count(Restaurant, source_id=source_id), 0)
        self.assertEqual(self.count(Favorite, restaurant_id=source_id), 1)

    def test_a_friends_only_restaurant_cannot_be_swiped_by_a_stranger(self):
        self.add(self.bob, "好友店", visibility="friends")

        for direction in ["like", "dislike"]:
            with self.subTest(direction=direction):
                self.assertEqual(self.swipe(self.alice, "好友店", direction).status_code, 404)
        self.assertEqual(self.count(Favorite), 0)
        self.assertEqual(self.count(Dislike), 0)

    def test_dislike_hides_a_friends_only_restaurant_from_home(self):
        self.make_friends()
        self.add(self.bob, "好友店", visibility="friends")
        self.assertIn("好友店", self.home(self.alice))

        self.swipe(self.alice, "好友店", "dislike")

        self.assertNotIn("好友店", self.home(self.alice))

    # ---- dislike (swipe left) ----

    def test_dislike_is_remembered_once(self):
        self.add(self.bob, "公開店", is_public="on")

        first = self.swipe(self.alice, "公開店", "dislike")
        second = self.swipe(self.alice, "公開店", "dislike")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.count(Dislike), 1)

    def test_dislike_hides_the_restaurant_for_that_user_only(self):
        self.add(self.bob, "公開店", is_public="on")
        self.assertIn("公開店", self.home(self.alice))

        self.swipe(self.alice, "公開店", "dislike")

        self.assertNotIn("公開店", self.home(self.alice))
        # Bob owns it and did not dislike it.
        self.assertIn("公開店", self.home(self.bob))

    def test_dislike_of_own_restaurant_only_hides_it_from_home(self):
        self.add(self.alice, "我的店")

        self.swipe(self.alice, "我的店", "dislike")

        self.assertNotIn("我的店", self.home(self.alice))
        self.assertIsNotNone(self.restaurant("我的店"))
        self.assertIn("我的店", self.alice.get("/restaurants/").get_data(as_text=True))

    def test_deleting_a_restaurant_removes_its_dislikes(self):
        self.add(self.bob, "公開店", is_public="on")
        rid = self.restaurant("公開店").id
        self.swipe(self.alice, "公開店", "dislike")

        self.bob.post(f"/restaurants/{rid}/delete")

        self.assertEqual(self.count(Dislike), 0)

    def test_one_user_cannot_have_two_dislike_rows_for_a_restaurant(self):
        self.add(self.bob, "公開店", is_public="on")
        rid = self.restaurant("公開店").id
        with self.app.app_context():
            alice_id = db.session.scalar(db.select(User.id).filter_by(username="alice"))
            db.session.add(Dislike(user_id=alice_id, restaurant_id=rid))
            db.session.commit()
            db.session.add(Dislike(user_id=alice_id, restaurant_id=rid))
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    # ---- bad requests ----

    def test_cannot_swipe_a_private_or_missing_restaurant(self):
        self.add(self.bob, "私房店")

        for direction in ["like", "dislike"]:
            with self.subTest(direction=direction):
                self.assertEqual(self.swipe(self.alice, "私房店", direction).status_code, 404)
        missing = self.alice.post("/restaurants/9999/swipe", json={"direction": "like"})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self.count(Dislike), 0)
        self.assertEqual(self.count(Restaurant, source_id=self.restaurant("私房店").id), 0)

    def test_invalid_direction_or_body_is_rejected(self):
        self.add(self.bob, "公開店", is_public="on")
        url = f"/restaurants/{self.restaurant('公開店').id}/swipe"

        for body in [{"direction": "up"}, {"direction": None}, {}, [1, 2]]:
            with self.subTest(body=body):
                response = self.alice.post(url, json=body)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.get_json()["ok"])
        not_json = self.alice.post(url, data="like", content_type="text/plain")
        self.assertEqual(not_json.status_code, 400)
        self.assertEqual(self.alice.get(url).status_code, 405)
        self.assertEqual(self.count(Dislike), 0)
        self.assertEqual(self.count(Restaurant), 1)

    def test_swipe_requires_login(self):
        self.add(self.bob, "公開店", is_public="on")
        url = f"/restaurants/{self.restaurant('公開店').id}/swipe"

        response = self.app.test_client().post(url, json={"direction": "dislike"})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertEqual(self.count(Dislike), 0)

    def test_swipe_needs_the_csrf_token(self):
        self.add(self.bob, "公開店", is_public="on")
        url = f"/restaurants/{self.restaurant('公開店').id}/swipe"
        # Turn CSRF checking on after the setup requests, which send no token.
        self.app.config["WTF_CSRF_ENABLED"] = True
        page = self.home(self.alice)
        token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)

        blocked = self.alice.post(url, json={"direction": "dislike"})

        self.assertNotEqual(blocked.status_code, 200)
        self.assertEqual(self.count(Dislike), 0)
        allowed = self.alice.post(
            url, json={"direction": "dislike"}, headers={"X-CSRFToken": token}
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(self.count(Dislike), 1)

    # ---- home page ----

    def test_home_shows_a_swipe_deck(self):
        self.add(self.alice, "A店")
        self.add(self.alice, "B店")

        html = self.home(self.alice)

        for name in ["A店", "B店"]:
            self.assertIn(f'data-swipe-url="/restaurants/{self.restaurant(name).id}/swipe"', html)
        self.assertEqual(html.count('class="swipe-card"'), 2)
        self.assertEqual(html.count('<article class="item">'), 2)
        self.assertIn('id="swipe-like"', html)
        self.assertIn('id="swipe-dislike"', html)
        self.assertIn("swipe.js", html)
        self.assertIn("換一批", html)

    def test_empty_home_has_no_swipe_deck(self):
        html = self.home(self.alice)

        self.assertIn("還沒有可以推薦的餐廳", html)
        self.assertNotIn("swipe-deck", html)
        self.assertNotIn("swipe.js", html)

    def test_swipe_script_is_served(self):
        response = self.alice.get("/static/swipe.js")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"swipe-deck", response.data)
        response.close()

    def test_swipe_script_handles_fingers_with_touch_events(self):
        response = self.alice.get("/static/swipe.js")
        script = response.get_data(as_text=True)
        response.close()

        for event in ["touchstart", "touchmove", "touchend", "touchcancel"]:
            self.assertIn(f"deck.addEventListener('{event}'", script)
        # Browsers ignore preventDefault() in a passive touchmove listener.
        self.assertIn("{ passive: false }", script)

    def test_every_element_the_swipe_script_looks_up_is_on_the_page(self):
        self.add(self.alice, "A店")
        response = self.alice.get("/static/swipe.js")
        ids = set(re.findall(r"getElementById\('([^']+)'\)", response.get_data(as_text=True)))
        response.close()

        html = self.home(self.alice)

        self.assertIn("swipe-deck", ids)
        for element_id in ids:
            self.assertIn(f'id="{element_id}"', html)
        self.assertIn('class="swipe-hint like"', html)
        self.assertIn('class="swipe-hint dislike"', html)

    def test_swipe_styles_suit_iphones(self):
        response = self.alice.get("/static/style.css")
        css = response.get_data(as_text=True).replace("\r\n", "\n")
        response.close()

        card = re.search(r"\n\.swipe-card \{(.*?)\n\}", css, re.S).group(1)
        for rule in [
            "touch-action: pan-y;",
            "-webkit-user-select: none;",
            "-webkit-touch-callout: none;",
        ]:
            self.assertIn(rule, card)
        # A card flying out must not widen the page.
        self.assertRegex(css, r"\.page:has\(> \.swipe-deck\) \{\s*overflow-x: clip;")


if __name__ == "__main__":
    unittest.main()
