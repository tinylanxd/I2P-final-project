import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from app import create_app
from app import restaurants as restaurants_module
from app.main import recommend
from app.models import Restaurant, db

# alice = 1, bob = 2, carol = 3, dave = 4, eve = 5
USERS = ("alice", "bob", "carol", "dave", "eve")
ALICE, BOB, CAROL, DAVE, EVE = range(1, 6)


class FriendsTestCase(unittest.TestCase):
    """alice and bob are friends, and so are alice and eve.
    carol sent alice a friend request that alice has not answered; dave is a
    stranger."""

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
            data = {"username": name, "password": "password1"}
            client.post("/register", data=data)
            client.post("/login", data=data)
            self.clients[name] = client
        self.befriend("alice", "bob")
        self.befriend("alice", "eve")
        self.invite("carol", ALICE)

    def invite(self, who, user_id):
        self.clients[who].post(f"/users/{user_id}/friend-request")

    def accept(self, who, user_id):
        self.clients[who].post(f"/users/{user_id}/friend-request/accept")

    def befriend(self, a, b):
        """a invites b and b accepts."""
        self.invite(a, USERS.index(b) + 1)
        self.accept(b, USERS.index(a) + 1)

    def unfriend(self, who, user_id):
        self.clients[who].post(f"/users/{user_id}/unfriend")

    def add(self, who, name, visibility="private", **extra):
        data = {
            "name": name,
            "address": "測試路 1 號",
            "visibility": visibility,
            **extra,
        }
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
            f"/restaurants/{rid}/edit",
            data={"name": "好友店", "address": "信義路", "visibility": "public"},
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
        # carol's request to alice is still pending, dave is a stranger.
        for who in ("carol", "dave"):
            with self.subTest(who=who):
                self.assertEqual(self.status(who, f"/restaurants/{self.rid}"), 404)

    def test_owner_sending_a_request_is_not_enough(self):
        self.invite("alice", DAVE)  # dave has not accepted
        self.assertEqual(self.status("dave", f"/restaurants/{self.rid}"), 404)

    def test_declined_request_gives_no_access(self):
        self.clients["alice"].post(f"/users/{CAROL}/friend-request/decline")
        self.assertEqual(self.status("carol", f"/restaurants/{self.rid}"), 404)
        self.assertNotIn("阿麗好友店", self.text("carol", "/home"))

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

    def test_unfriend_removes_access_right_away(self):
        # Either side can end the friendship: alice drops bob, and eve drops alice.
        for who, viewer, other_id in (("alice", "bob", BOB), ("eve", "eve", ALICE)):
            with self.subTest(who=who):
                self.clients[viewer].post(f"/restaurants/{self.rid}/favorite")
                favorites = self.text(viewer, "/restaurants/?scope=favorites")
                self.assertIn("阿麗好友店", favorites)
                self.assertIn("阿麗好友店", self.text(viewer, f"/users/{ALICE}"))
                self.assertIn(
                    "阿麗好友店",
                    self.text(viewer, f"/restaurants/?scope=friends&friend={ALICE}"),
                )

                self.unfriend(who, other_id)

                self.assertEqual(self.status(viewer, f"/restaurants/{self.rid}"), 404)
                for path in (
                    "/restaurants/?scope=favorites",
                    f"/restaurants/?scope=friends&friend={ALICE}",
                    f"/restaurants/pick?scope=friends&friend={ALICE}&draw=1&count=5",
                    f"/users/{ALICE}",
                    "/home",
                ):
                    self.assertNotIn("阿麗好友店", self.text(viewer, path), path)
                self.assertEqual(
                    self.clients[viewer]
                    .post(f"/restaurants/{self.rid}/review", data={"stars": "5"})
                    .status_code,
                    404,
                )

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
        # carol's request is still pending, so she is not offered.
        self.assertNotIn('name="friend" value="3"', html)

    def test_no_friend_chosen_shows_only_mine(self):
        html = self.text("alice", "/restaurants/?scope=friends")
        self.assertEqual(self.names(html), {"阿麗私房店"})
        self.assertIn("還沒有勾選好友", html)

    def test_forged_friend_ids_are_ignored(self):
        # carol (pending request), dave (stranger) and a user that does not exist.
        html = self.text(
            "alice", "/restaurants/?scope=friends&friend=3&friend=4&friend=99&friend=x"
        )
        self.assertEqual(self.names(html), {"阿麗私房店"})

    def test_stranger_cannot_use_friend_ids_to_see_bobs_friends_only(self):
        html = self.text("dave", "/restaurants/?scope=friends&friend=2&friend=1")
        self.assertEqual(self.names(html), {"大衛好友店"})

    def test_unfriended_id_is_ignored(self):
        self.unfriend("bob", ALICE)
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


class ProfileRestaurantsTests(FriendsTestCase):
    """bob's restaurants on his profile, as seen by different people.

    alice is bob's friend; carol sent bob a request; bob sent dave a request.
    """

    def setUp(self):
        super().setUp()
        self.invite("carol", BOB)
        self.invite("bob", DAVE)
        self.public_id = self.add("bob", "阿寶公開店", "public")
        self.friends_id = self.add("bob", "阿寶好友店", "friends")
        self.private_id = self.add("bob", "阿寶私房店", "private")
        # Someone else's restaurants never show on bob's profile.
        self.add("alice", "阿麗公開店", "public")

    def names(self, html):
        everything = ("阿寶公開店", "阿寶好友店", "阿寶私房店", "阿麗公開店")
        return {name for name in everything if name in html}

    def logged_out_text(self, path):
        response = self.app.test_client().get(path)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_owner_sees_everything_with_visibility_labels(self):
        html = self.text("bob", f"/users/{BOB}")
        self.assertEqual(self.names(html), {"阿寶公開店", "阿寶好友店", "阿寶私房店"})
        self.assertIn('<span class="badge">已公開</span>', html)
        self.assertIn('<span class="badge">好友可見</span>', html)
        self.assertIn('<span class="meta">私人</span>', html)

    def test_friend_sees_public_and_friends_only(self):
        html = self.text("alice", f"/users/{BOB}")
        self.assertEqual(self.names(html), {"阿寶公開店", "阿寶好友店"})
        # Labels are for the owner only.
        self.assertNotIn('<span class="meta">私人</span>', html)

    def test_pending_sender_sees_public_only(self):
        self.assertEqual(self.names(self.text("carol", f"/users/{BOB}")), {"阿寶公開店"})

    def test_pending_receiver_sees_public_only(self):
        self.assertEqual(self.names(self.text("dave", f"/users/{BOB}")), {"阿寶公開店"})

    def test_stranger_sees_public_only(self):
        self.assertEqual(self.names(self.text("eve", f"/users/{BOB}")), {"阿寶公開店"})

    def test_logged_out_sees_public_only(self):
        self.assertEqual(self.names(self.logged_out_text(f"/users/{BOB}")), {"阿寶公開店"})

    def test_logged_out_never_sees_friends_only_or_private(self):
        self.clients["bob"].post(
            f"/restaurants/{self.public_id}/share", data={"visibility": "private"}
        )
        html = self.logged_out_text(f"/users/{BOB}")
        self.assertEqual(self.names(html), set())
        self.assertIn("目前沒有你看得到的餐廳", html)

    def test_unfriend_hides_friends_only_again(self):
        self.unfriend("bob", ALICE)
        self.assertEqual(self.names(self.text("alice", f"/users/{BOB}")), {"阿寶公開店"})

    def test_names_link_to_detail_pages(self):
        html = self.text("alice", f"/users/{BOB}")
        self.assertIn(f'href="/restaurants/{self.public_id}"', html)
        self.assertIn(f'href="/restaurants/{self.friends_id}"', html)
        self.assertNotIn(f'href="/restaurants/{self.private_id}"', html)

    def test_empty_states(self):
        self.assertIn("你還沒有新增餐廳", self.text("dave", f"/users/{DAVE}"))
        self.assertIn("目前沒有你看得到的餐廳", self.text("alice", f"/users/{DAVE}"))


class UnfriendConfirmTests(FriendsTestCase):
    WARNING = "刪除後你們就不再是好友，雙方都看不到彼此設成好友可見的餐廳"

    def test_profile_of_a_friend_warns(self):
        html = self.text("alice", f"/users/{BOB}")
        self.assertIn(f"onsubmit=\"return confirm('確定要刪除好友嗎？{self.WARNING}。')\"", html)
        self.assertIn(f'action="/users/{BOB}/unfriend"', html)

    def test_other_buttons_have_no_confirm(self):
        self.invite("alice", DAVE)
        for who, path in (
            ("dave", f"/users/{BOB}"),  # add friend
            ("alice", f"/users/{DAVE}"),  # cancel
            ("alice", f"/users/{CAROL}"),  # accept / decline
        ):
            with self.subTest(who=who, path=path):
                self.assertNotIn("confirm(", self.text(who, path))

    def test_friends_page_rows_warn(self):
        html = self.text("alice", "/friends")
        # bob and eve are both friends.
        self.assertEqual(html.count(self.WARNING), 2)

    def test_search_results_match_each_relation(self):
        # The friends list below the results always has bob and eve.
        html = self.text("alice", "/friends?q=dave")
        self.assertEqual(html.count(self.WARNING), 2)
        html = self.text("alice", "/friends?q=bob")
        self.assertEqual(html.count(self.WARNING), 3)


class FriendsPageSectionTests(FriendsTestCase):
    RECEIVED = "<h2>收到的邀請</h2>"
    SENT = "<h2>已送出的邀請</h2>"
    FRIENDS = "<h2>好友</h2>"

    def section(self, html, heading):
        start = html.index(heading)
        ends = [html.find(h, start + 1) for h in (self.SENT, self.FRIENDS)]
        end = min(e for e in ends if e > start)
        return html[start:end]

    def test_received_lists_pending_requests_with_accept_and_decline(self):
        section = self.section(self.text("alice", "/friends"), self.RECEIVED)
        self.assertIn(f'href="/users/{CAROL}"', section)
        self.assertIn(f'action="/users/{CAROL}/friend-request/accept"', section)
        self.assertIn(f'action="/users/{CAROL}/friend-request/decline"', section)
        for other in (BOB, DAVE, EVE):
            self.assertNotIn(f'href="/users/{other}"', section)

    def test_sent_lists_own_requests_with_cancel(self):
        html = self.text("carol", "/friends")
        self.assertNotIn(self.RECEIVED, html)
        section = self.section(html, self.SENT)
        self.assertIn(f'href="/users/{ALICE}"', section)
        self.assertIn(f'action="/users/{ALICE}/friend-request/cancel"', section)
        self.assertIn("已送出邀請", section)

    def test_friend_rows_have_unfriend_buttons(self):
        html = self.text("alice", "/friends")
        friends = html[html.index(self.FRIENDS) :]
        for other in (BOB, EVE):
            self.assertIn(f'action="/users/{other}/unfriend"', friends)
        self.assertNotIn(f'href="/users/{CAROL}"', friends)

    def test_accepting_moves_the_row_to_friends(self):
        response = self.clients["alice"].post(
            f"/users/{CAROL}/friend-request/accept",
            data={"next": "/friends"},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        self.assertIn("你和 carol 已成為好友", html)
        self.assertNotIn(self.RECEIVED, html)
        self.assertIn(f'action="/users/{CAROL}/unfriend"', html)

    def test_sections_hidden_when_empty(self):
        html = self.text("bob", "/friends")
        self.assertNotIn(self.RECEIVED, html)
        self.assertNotIn(self.SENT, html)
        self.assertIn(self.FRIENDS, html)

    def test_search_results_show_the_matching_buttons(self):
        self.invite("alice", DAVE)
        expected = {
            "bob": f'action="/users/{BOB}/unfriend"',
            "carol": f'action="/users/{CAROL}/friend-request/accept"',
            "dave": f'action="/users/{DAVE}/friend-request/cancel"',
        }
        for q, action in expected.items():
            with self.subTest(q=q):
                html = self.text("alice", f"/friends?q={q}")
                results = html[html.index("<h2>搜尋結果</h2>") :]
                self.assertIn(action, results)
        # A stranger to alice gets the add button.
        html = self.text("dave", "/friends?q=eve")
        self.assertIn(f'action="/users/{EVE}/friend-request"', html)
        self.assertIn("＋ 加好友", html)


class FriendPickerTests(FriendsTestCase):
    def test_pick_page_hides_checkboxes_unless_scope_is_friends(self):
        html = self.text("alice", "/restaurants/pick?scope=mine")
        self.assertIn('<select name="scope" data-friend-picker="friend-picker">', html)
        self.assertIn('<div id="friend-picker" hidden>', html)
        # Still in the page, so the script can show them without a reload.
        self.assertIn(f'name="friend" value="{BOB}"', html)
        self.assertIn("friend_picker.js", html)

    def test_pick_page_shows_checkboxes_for_friends_scope(self):
        html = self.text("alice", "/restaurants/pick?scope=friends")
        self.assertIn('<div id="friend-picker" >', html)
        self.assertNotIn('<div id="friend-picker" hidden>', html)

    def test_pick_page_without_friends(self):
        html = self.text("dave", "/restaurants/pick?scope=mine")
        self.assertIn('<div id="friend-picker" hidden>', html)
        self.assertIn("你還沒有好友", html)
        self.assertNotIn('name="friend"', html)
        html = self.text("dave", "/restaurants/pick?scope=friends")
        self.assertIn('<div id="friend-picker" >', html)

    def test_select_all_buttons_on_both_pages(self):
        for path in ("/restaurants/?scope=friends", "/restaurants/pick?scope=friends"):
            with self.subTest(path=path):
                html = self.text("alice", path)
                self.assertIn('<fieldset class="friend-picker">', html)
                self.assertIn('<div class="friend-picker-tools" hidden>', html)
                self.assertRegex(html, r'<button type="button"[^>]*data-check="all">全選</button>')
                self.assertRegex(html, r'<button type="button"[^>]*data-check="none">全不選</button>')
                self.assertIn('<div class="friend-options">', html)
                self.assertIn("friend_picker.js", html)

    def test_list_page_without_friends_has_no_buttons(self):
        html = self.text("dave", "/restaurants/?scope=friends")
        self.assertIn("你還沒有好友", html)
        self.assertNotIn("data-check=", html)

    def test_other_list_tabs_have_no_picker(self):
        html = self.text("alice", "/restaurants/?scope=mine")
        self.assertNotIn("friend-picker", html)
        self.assertNotIn("friend_picker.js", html)

    def test_script_and_styles_are_served(self):
        client = self.clients["alice"]
        script = client.get("/static/friend_picker.js")
        self.assertEqual(script.status_code, 200)
        js = script.get_data(as_text=True)
        script.close()
        self.assertIn("data-check", js)
        self.assertIn("data-friend-picker", js)
        style = client.get("/static/style.css")
        css = style.get_data(as_text=True)
        style.close()
        for selector in ("[hidden]", ".friend-picker-tools", ".friend-options"):
            self.assertIn(selector, css)


class FriendsQueryCountTests(FriendsTestCase):
    def calls(self, path):
        with mock.patch.object(
            restaurants_module, "friends_of", wraps=restaurants_module.friends_of
        ) as spy:
            self.text("alice", path)
        return spy.call_count

    def test_list_loads_friends_only_on_friends_tab(self):
        for scope in ("mine", "public", "favorites"):
            with self.subTest(scope=scope):
                self.assertEqual(self.calls(f"/restaurants/?scope={scope}"), 0)
        self.assertEqual(self.calls(f"/restaurants/?scope=friends&friend={BOB}"), 1)

    def test_pick_loads_friends_once(self):
        for scope in ("mine", "friends"):
            with self.subTest(scope=scope):
                path = f"/restaurants/pick?scope={scope}&friend={BOB}&draw=1"
                self.assertEqual(self.calls(path), 1)


class RecommendTests(FriendsTestCase):
    def test_others_include_friends_only_from_friends(self):
        self.add("bob", "阿寶公開店", "public")
        self.add("bob", "阿寶好友店", "friends")
        self.add("dave", "大衛好友店", "friends")
        with self.app.app_context():
            picks, _ = recommend(ALICE)
            names = {r.name for r in picks}
        self.assertEqual(names, {"阿寶公開店", "阿寶好友店"})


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
        client.post("/login", data={"username": name, "password": "password1"})
        return client

    def test_old_rows_keep_private_and_public(self):
        app = self.make_app()
        for name in ("alice", "bob"):
            app.test_client().post("/register", data={"username": name, "password": "password1"})
        alice = self.login(app, "alice")
        bob = self.login(app, "bob")
        address = {"address": "測試路 1 號"}
        alice.post(
            "/restaurants/new", data={"name": "老公開店", "is_public": "on", **address}
        )
        alice.post("/restaurants/new", data={"name": "老私房店", **address})
        # Make them friends, to show old private rows do not become friends-only.
        alice.post("/users/2/friend-request")
        bob.post("/users/1/friend-request/accept")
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
