import re
import unittest

from sqlalchemy.exc import IntegrityError

from app import create_app
from app.models import FriendRequest, Friendship, Restaurant, db
from app.social import are_friends, friend_id_set, friends_of

ALICE, BOB, CAROL = 1, 2, 3


class SocialTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.client = self.app.test_client()
        # alice = 1, bob = 2, carol = 3
        for name in ("alice", "bob", "carol"):
            self.client.post("/register", data={"username": name, "password": "password1"})
        self.login("alice")

    def login(self, username):
        self.client.post("/logout")
        self.client.post("/login", data={"username": username, "password": "password1"})

    def post(self, path, **data):
        return self.client.post(path, data=data, follow_redirects=True)

    def text(self, path):
        return self.client.get(path).get_data(as_text=True)

    def requests(self):
        """{(sender_id, receiver_id)} of pending requests."""
        with self.app.app_context():
            return {
                (r.sender_id, r.receiver_id)
                for r in db.session.scalars(db.select(FriendRequest))
            }

    def friendships(self):
        """{(smaller id, larger id)}"""
        with self.app.app_context():
            return {
                (f.user_low_id, f.user_high_id)
                for f in db.session.scalars(db.select(Friendship))
            }

    def make_friends(self, a="alice", b="bob"):
        ids = {"alice": ALICE, "bob": BOB, "carol": CAROL}
        self.login(a)
        self.post(f"/users/{ids[b]}/friend-request")
        self.login(b)
        self.post(f"/users/{ids[a]}/friend-request/accept")
        self.login("alice")


class SendRequestTests(SocialTestCase):
    def test_send_creates_a_pending_request_only(self):
        response = self.post(f"/users/{BOB}/friend-request")
        self.assertIn("已送出好友邀請給 bob", response.get_data(as_text=True))
        self.assertEqual(self.requests(), {(ALICE, BOB)})
        self.assertEqual(self.friendships(), set())

    def test_sending_twice_keeps_one_request(self):
        self.post(f"/users/{BOB}/friend-request")
        response = self.post(f"/users/{BOB}/friend-request")
        self.assertIn("等待對方同意", response.get_data(as_text=True))
        self.assertEqual(self.requests(), {(ALICE, BOB)})

    def test_cannot_add_self(self):
        response = self.post(f"/users/{ALICE}/friend-request")
        self.assertIn("不能加自己為好友", response.get_data(as_text=True))
        self.assertEqual(self.requests(), set())

    def test_inviting_a_friend_changes_nothing(self):
        self.make_friends()
        response = self.post(f"/users/{BOB}/friend-request")
        self.assertIn("你和 bob 已經是好友", response.get_data(as_text=True))
        self.assertEqual(self.requests(), set())
        self.assertEqual(self.friendships(), {(ALICE, BOB)})

    def test_requests_both_ways_make_friends(self):
        self.post(f"/users/{BOB}/friend-request")
        self.login("bob")
        response = self.post(f"/users/{ALICE}/friend-request")
        self.assertIn("你和 alice 已成為好友", response.get_data(as_text=True))
        # No second request; the first one is used up.
        self.assertEqual(self.requests(), set())
        self.assertEqual(self.friendships(), {(ALICE, BOB)})

    def test_unknown_user_is_404(self):
        for path in (
            "/users/99/friend-request",
            "/users/99/friend-request/accept",
            "/users/99/friend-request/decline",
            "/users/99/friend-request/cancel",
            "/users/99/unfriend",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path).status_code, 404)

    def test_requires_login(self):
        self.client.post("/logout")
        for action in ("friend-request", "friend-request/accept", "unfriend"):
            with self.subTest(action=action):
                response = self.client.post(f"/users/{BOB}/{action}")
                self.assertIn("/login", response.headers["Location"])
        self.assertEqual(self.requests(), set())

    def test_get_changes_nothing(self):
        self.post(f"/users/{CAROL}/friend-request")  # pending alice -> carol
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request")  # pending bob -> alice
        self.login("alice")
        before = (self.requests(), self.friendships())
        for path in (
            f"/users/{BOB}/friend-request",
            f"/users/{BOB}/friend-request/accept",
            f"/users/{BOB}/friend-request/decline",
            f"/users/{CAROL}/friend-request/cancel",
            f"/users/{BOB}/unfriend",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 405)
        self.assertEqual((self.requests(), self.friendships()), before)

    def test_redirects_to_next(self):
        response = self.client.post(
            f"/users/{BOB}/friend-request", data={"next": "/friends?q=b"}
        )
        self.assertEqual(response.headers["Location"], "/friends?q=b")

    def test_ignores_offsite_next(self):
        for target in ("https://evil.example/", "//evil.example/", "/\\evil.example"):
            response = self.client.post(
                f"/users/{BOB}/friend-request", data={"next": target}
            )
            self.assertEqual(response.headers["Location"], f"/users/{BOB}")


class AnswerRequestTests(SocialTestCase):
    def setUp(self):
        super().setUp()
        self.post(f"/users/{BOB}/friend-request")  # alice -> bob

    def test_receiver_accepts(self):
        self.login("bob")
        response = self.post(f"/users/{ALICE}/friend-request/accept")
        self.assertIn("你和 alice 已成為好友", response.get_data(as_text=True))
        self.assertEqual(self.requests(), set())
        self.assertEqual(self.friendships(), {(ALICE, BOB)})
        with self.app.app_context():
            self.assertTrue(are_friends(ALICE, BOB))
            self.assertTrue(are_friends(BOB, ALICE))
            self.assertEqual([u.id for u in friends_of(ALICE)], [BOB])
            self.assertEqual(friend_id_set(BOB), {ALICE})

    def test_accepting_twice_is_harmless(self):
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request/accept")
        response = self.post(f"/users/{ALICE}/friend-request/accept")
        self.assertIn("已經是好友", response.get_data(as_text=True))
        self.assertEqual(self.friendships(), {(ALICE, BOB)})

    def test_receiver_declines(self):
        self.login("bob")
        response = self.post(f"/users/{ALICE}/friend-request/decline")
        self.assertIn("已拒絕 alice 的好友邀請", response.get_data(as_text=True))
        self.assertEqual(self.requests(), set())
        self.assertEqual(self.friendships(), set())

    def test_declined_sender_can_ask_again(self):
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request/decline")
        self.login("alice")
        self.post(f"/users/{BOB}/friend-request")
        self.assertEqual(self.requests(), {(ALICE, BOB)})

    def test_sender_cancels(self):
        response = self.post(f"/users/{BOB}/friend-request/cancel")
        self.assertIn("已取消送給 bob 的好友邀請", response.get_data(as_text=True))
        self.assertEqual(self.requests(), set())
        # bob can no longer accept it.
        self.login("bob")
        response = self.post(f"/users/{ALICE}/friend-request/accept")
        self.assertIn("找不到這個好友邀請", response.get_data(as_text=True))
        self.assertEqual(self.friendships(), set())

    def test_sender_cannot_accept_or_decline_own_request(self):
        # alice -> bob; alice pressing accept/decline "on bob" looks for bob -> alice.
        for action in ("accept", "decline"):
            with self.subTest(action=action):
                response = self.post(f"/users/{BOB}/friend-request/{action}")
                self.assertIn("找不到這個好友邀請", response.get_data(as_text=True))
        self.assertEqual(self.requests(), {(ALICE, BOB)})
        self.assertEqual(self.friendships(), set())

    def test_receiver_cannot_cancel(self):
        self.login("bob")
        response = self.post(f"/users/{ALICE}/friend-request/cancel")
        self.assertIn("找不到這個好友邀請", response.get_data(as_text=True))
        self.assertEqual(self.requests(), {(ALICE, BOB)})

    def test_third_party_cannot_touch_the_request(self):
        self.login("carol")
        for action in ("friend-request/accept", "friend-request/decline"):
            with self.subTest(action=action):
                self.post(f"/users/{ALICE}/{action}")
        self.post(f"/users/{BOB}/friend-request/cancel")
        self.post(f"/users/{ALICE}/unfriend")
        self.post(f"/users/{BOB}/unfriend")
        self.assertEqual(self.requests(), {(ALICE, BOB)})
        self.assertEqual(self.friendships(), set())

    def test_actions_on_self_are_404(self):
        for action in (
            "friend-request/accept",
            "friend-request/decline",
            "friend-request/cancel",
            "unfriend",
        ):
            with self.subTest(action=action):
                self.assertEqual(
                    self.client.post(f"/users/{ALICE}/{action}").status_code, 404
                )
        self.assertEqual(self.requests(), {(ALICE, BOB)})


class UnfriendTests(SocialTestCase):
    def test_either_side_can_unfriend(self):
        for who, other in (("alice", BOB), ("bob", ALICE)):
            with self.subTest(who=who):
                self.make_friends()
                self.login(who)
                response = self.post(f"/users/{other}/unfriend")
                self.assertIn("已刪除好友", response.get_data(as_text=True))
                self.assertEqual(self.friendships(), set())
                with self.app.app_context():
                    self.assertFalse(are_friends(ALICE, BOB))

    def test_unfriend_a_non_friend_changes_nothing(self):
        self.make_friends()
        self.login("carol")
        response = self.post(f"/users/{ALICE}/unfriend")
        self.assertIn("不是好友", response.get_data(as_text=True))
        self.assertEqual(self.friendships(), {(ALICE, BOB)})

    def test_unfriended_users_can_become_friends_again(self):
        self.make_friends()
        self.post(f"/users/{BOB}/unfriend")
        self.make_friends()
        self.assertEqual(self.friendships(), {(ALICE, BOB)})


class ProfileTests(SocialTestCase):
    def test_buttons_follow_the_relation(self):
        # none
        page = self.text(f"/users/{BOB}")
        self.assertIn(f'action="/users/{BOB}/friend-request"', page)
        self.assertIn("＋ 加好友", page)
        # sent
        self.post(f"/users/{BOB}/friend-request")
        page = self.text(f"/users/{BOB}")
        self.assertIn("已送出邀請", page)
        self.assertIn(f'action="/users/{BOB}/friend-request/cancel"', page)
        self.assertNotIn("＋ 加好友", page)
        # received, from bob's side
        self.login("bob")
        page = self.text(f"/users/{ALICE}")
        self.assertIn("想加你為好友", page)
        self.assertIn(f'action="/users/{ALICE}/friend-request/accept"', page)
        self.assertIn(f'action="/users/{ALICE}/friend-request/decline"', page)
        # friend
        self.post(f"/users/{ALICE}/friend-request/accept")
        page = self.text(f"/users/{ALICE}")
        self.assertIn('<span class="badge">好友</span>', page)
        self.assertIn(f'action="/users/{ALICE}/unfriend"', page)
        self.assertIn("確定要刪除好友嗎？", page)

    def test_shows_friend_count_not_followers(self):
        self.make_friends("alice", "bob")
        self.make_friends("carol", "bob")
        page = self.text(f"/users/{BOB}")
        self.assertIn("<strong>2</strong> 位好友", page)
        self.assertNotIn("粉絲", page)
        self.assertNotIn("追蹤", page)
        self.assertIn("<strong>1</strong> 位好友", self.text(f"/users/{CAROL}"))

    def test_pending_request_does_not_count_as_friend(self):
        self.post(f"/users/{BOB}/friend-request")
        page = self.text(f"/users/{BOB}")
        self.assertIn("<strong>0</strong> 位好友", page)
        self.assertNotIn('<span class="badge">好友</span>', page)

    def test_no_buttons_on_own_profile(self):
        page = self.text(f"/users/{ALICE}")
        self.assertNotIn("friend-request", page)
        self.assertNotIn("unfriend", page)

    def test_no_buttons_when_logged_out(self):
        self.client.post("/logout")
        page = self.text(f"/users/{BOB}")
        self.assertIn("位好友", page)
        self.assertNotIn("＋ 加好友", page)

    def test_old_follow_pages_are_gone(self):
        for path in (
            f"/users/{BOB}/followers",
            f"/users/{BOB}/following",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        for path in (f"/users/{BOB}/follow", f"/users/{BOB}/unfollow"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path).status_code, 404)


class FriendsPageTests(SocialTestCase):
    def test_lists_friends_only(self):
        self.make_friends("alice", "bob")
        self.post(f"/users/{CAROL}/friend-request")  # pending

        page = self.text("/friends")
        friends = page.split("<h2>好友</h2>")[1]
        self.assertIn("bob", friends)
        self.assertNotIn("carol", friends)
        self.assertNotIn("追蹤", page)

    def test_no_friends_message(self):
        self.assertIn("還沒有好友", self.text("/friends"))

    def test_search_by_username_and_nickname(self):
        self.login("carol")
        self.post("/settings/profile", nickname="小卡")
        self.login("alice")

        self.assertIn("bob", self.text("/friends?q=BO"))
        page = self.text("/friends?q=小卡")
        self.assertIn("小卡", page)
        self.assertIn("@carol", page)

    def test_search_excludes_self(self):
        page = self.text("/friends?q=alice")
        self.assertIn("找不到符合「alice」的使用者", page)

    def test_search_treats_wildcards_literally(self):
        self.assertIn("找不到符合", self.text("/friends?q=%25"))
        self.assertIn("找不到符合", self.text("/friends?q=_"))

    def test_friends_requires_login(self):
        self.client.post("/logout")
        response = self.client.get("/friends")
        self.assertIn("/login", response.headers["Location"])

    def test_home_links_to_friends(self):
        self.assertIn('href="/friends"', self.text("/home"))


class NavCountTests(SocialTestCase):
    COUNT = re.compile(r'<span class="nav-count"[^>]*>(\d+)</span>')

    def nav_count(self, path="/home"):
        html = self.text(path)
        nav = html[html.index('class="site-nav"') : html.index("</header>")]
        found = self.COUNT.findall(nav)
        return int(found[0]) if found else 0

    def test_hidden_at_zero(self):
        self.assertNotIn("nav-count", self.text("/home"))

    def test_counts_received_requests_only(self):
        self.post(f"/users/{BOB}/friend-request")  # sent by alice: not counted
        self.assertEqual(self.nav_count(), 0)
        self.login("carol")
        self.post(f"/users/{ALICE}/friend-request")
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request")  # makes bob and alice friends
        self.login("alice")
        self.assertEqual(self.nav_count(), 1)  # carol only

    def test_shown_on_every_page_and_next_to_friends_button(self):
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request")
        self.login("carol")
        self.post(f"/users/{ALICE}/friend-request")
        self.login("alice")
        for path in ("/home", "/restaurants/", "/friends", f"/users/{BOB}", "/settings"):
            with self.subTest(path=path):
                self.assertEqual(self.nav_count(path), 2)
        html = self.text("/home")
        self.assertRegex(
            html, r'href="/friends"[^>]*>👥 好友<span class="nav-count"[^>]*>2</span></a>'
        )

    def test_goes_down_after_answering(self):
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request")
        self.login("carol")
        self.post(f"/users/{ALICE}/friend-request")
        self.login("alice")
        self.post(f"/users/{BOB}/friend-request/accept")
        self.assertEqual(self.nav_count(), 1)
        self.post(f"/users/{CAROL}/friend-request/decline")
        self.assertEqual(self.nav_count(), 0)


class PendingAccessTests(SocialTestCase):
    """A pending request never shows friends-only restaurants."""

    def setUp(self):
        super().setUp()
        self.login("bob")
        self.post(
            "/restaurants/new",
            name="阿寶好友店",
            address="測試路 1 號",
            visibility="friends",
        )
        with self.app.app_context():
            self.rid = db.session.scalar(db.select(Restaurant.id))
        self.login("alice")

    def assert_hidden(self, who):
        self.login(who)
        self.assertEqual(self.client.get(f"/restaurants/{self.rid}").status_code, 404)
        for path in (
            f"/users/{BOB}",
            "/home",
            f"/restaurants/?scope=friends&friend={BOB}",
            f"/restaurants/pick?scope=friends&friend={BOB}&draw=1&count=5",
        ):
            self.assertNotIn("阿寶好友店", self.text(path), path)
        self.assertEqual(
            self.client.post(f"/restaurants/{self.rid}/favorite").status_code, 404
        )

    def test_either_direction_of_pending_gives_nothing(self):
        self.login("alice")
        self.post(f"/users/{BOB}/friend-request")  # alice -> bob
        self.login("bob")
        self.post(f"/users/{CAROL}/friend-request")  # bob -> carol
        self.assertEqual(self.requests(), {(ALICE, BOB), (BOB, CAROL)})
        self.assert_hidden("alice")
        self.assert_hidden("carol")

    def test_declined_gives_nothing(self):
        self.post(f"/users/{BOB}/friend-request")
        self.assertEqual(self.requests(), {(ALICE, BOB)})
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request/decline")
        self.assert_hidden("alice")

    def test_accepted_gives_access(self):
        self.post(f"/users/{BOB}/friend-request")
        self.login("bob")
        self.post(f"/users/{ALICE}/friend-request/accept")
        self.login("alice")
        self.assertEqual(self.client.get(f"/restaurants/{self.rid}").status_code, 200)


class DatabaseTests(SocialTestCase):
    def assert_rejected(self, row):
        with self.app.app_context():
            db.session.add(row)
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_request_constraints(self):
        self.assert_rejected(FriendRequest(sender_id=1, receiver_id=1))
        with self.app.app_context():
            db.session.add(FriendRequest(sender_id=1, receiver_id=2))
            db.session.commit()
        self.assert_rejected(FriendRequest(sender_id=1, receiver_id=2))

    def test_friendship_constraints(self):
        self.assert_rejected(Friendship.of(1, 1))
        # The wrong order is refused, so a pair can only be stored one way.
        self.assert_rejected(Friendship(user_low_id=2, user_high_id=1))
        with self.app.app_context():
            db.session.add(Friendship.of(2, 1))
            db.session.commit()
        self.assert_rejected(Friendship.of(1, 2))
        self.assertEqual(self.friendships(), {(1, 2)})


if __name__ == "__main__":
    unittest.main()
