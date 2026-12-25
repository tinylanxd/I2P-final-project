import time
import unittest
from unittest import mock

from werkzeug.security import generate_password_hash

from app import create_app, throttle
from app.models import User, db


class AuthTestCase(unittest.TestCase):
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

    def post(self, path, username="alice", password="password1"):
        return self.client.post(
            path,
            data={"username": username, "password": password},
            follow_redirects=True,
        )

    def users(self):
        with self.app.app_context():
            return db.session.scalars(db.select(User)).all()

    def test_register_stores_hashed_password(self):
        response = self.post("/register", password="secret-word")

        self.assertIn("註冊成功", response.get_data(as_text=True))
        self.assertEqual(response.request.path, "/home")
        users = self.users()
        self.assertEqual(len(users), 1)
        self.assertNotIn("secret-word", users[0].password_hash)

    def test_register_logs_in(self):
        response = self.client.post(
            "/register", data={"username": "alice", "password": "password1"}
        )

        self.assertIn("expires=", response.headers["Set-Cookie"].lower())
        self.assertEqual(self.client.get("/restaurants/").status_code, 200)

    def test_failed_register_does_not_log_in(self):
        self.post("/register", username="")

        self.assertEqual(self.client.get("/restaurants/").status_code, 302)

    def test_duplicate_username_is_rejected(self):
        self.post("/register")
        response = self.post("/register", password="other-password")

        self.assertIn("已被使用", response.get_data(as_text=True))
        self.assertEqual(len(self.users()), 1)

    def test_username_is_case_sensitive(self):
        self.post("/register", username="Alice")
        self.post("/register", username="alice")

        self.assertEqual(len(self.users()), 2)

    def test_username_surrounding_spaces_are_removed(self):
        self.post("/register", username="  alice  ")

        self.assertEqual(self.users()[0].username, "alice")

    def test_username_length_limit(self):
        self.post("/register", username="a" * 30)
        response = self.post("/register", username="a" * 31)

        self.assertIn("不能超過", response.get_data(as_text=True))
        self.assertEqual(len(self.users()), 1)

    def test_blank_fields_are_rejected(self):
        for username, password in [("   ", "password1"), ("alice", "   "), ("alice", "")]:
            with self.subTest(username=username, password=password):
                self.post("/register", username=username, password=password)
                self.assertEqual(self.users(), [])

    def test_new_passwords_need_eight_characters(self):
        response = self.post("/register", password="1234567")
        self.assertIn("至少要 8 個字元", response.get_data(as_text=True))
        self.assertEqual(self.users(), [])

        self.assertEqual(
            self.post("/register", password="12345678").request.path, "/home"
        )

    def test_older_short_passwords_still_log_in(self):
        with self.app.app_context():
            db.session.add(
                User(username="alice", password_hash=generate_password_hash("1"))
            )
            db.session.commit()

        self.assertEqual(self.post("/login", password="1").request.path, "/home")

    def test_repeated_failures_have_to_wait(self):
        self.post("/register")
        self.client.post("/logout")
        for _ in range(throttle.MAX_FAILURES):
            self.assertEqual(self.post("/login", password="wrong").status_code, 200)

        blocked = self.post("/login")  # even the right password
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("登入失敗太多次", blocked.get_data(as_text=True))
        # Other accounts are not affected.
        self.assertEqual(self.post("/login", username="bob").status_code, 200)

        later = time.monotonic() + throttle.WAIT_S + 1
        with mock.patch.object(throttle.time, "monotonic", return_value=later):
            self.assertEqual(self.post("/login").request.path, "/home")

    def test_logging_in_resets_the_failures(self):
        self.post("/register")
        for _ in range(2):
            for _ in range(throttle.MAX_FAILURES - 1):
                self.post("/login", password="wrong")
            self.assertEqual(self.post("/login").request.path, "/home")

    def test_login_leads_to_home(self):
        self.post("/register")
        response = self.post("/login")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request.path, "/home")

    def test_login_failures_show_the_same_error(self):
        self.post("/register")

        for username, password in [("alice", "wrong"), ("nobody", "password1"), ("ALICE", "password1")]:
            with self.subTest(username=username):
                response = self.post("/login", username=username, password=password)
                self.assertEqual(response.request.path, "/login")
                self.assertIn("用戶名或密碼錯誤", response.get_data(as_text=True))

    def test_home_requires_login(self):
        response = self.client.get("/home", follow_redirects=True)

        self.assertEqual(response.request.path, "/login")

    def test_login_is_kept_after_the_browser_closes(self):
        self.post("/register")
        response = self.client.post(
            "/login", data={"username": "alice", "password": "password1"}
        )

        cookie = response.headers["Set-Cookie"].lower()
        self.assertIn("expires=", cookie)

    def test_session_for_missing_user_is_rejected(self):
        self.post("/register")
        self.post("/login")
        with self.app.app_context():
            db.session.execute(db.delete(User))
            db.session.commit()

        response = self.client.get("/home", follow_redirects=True)

        self.assertEqual(response.request.path, "/login")

    def test_logout_ends_session(self):
        self.post("/register")
        self.post("/login")

        response = self.client.post("/logout", follow_redirects=True)

        self.assertEqual(response.request.path, "/login")
        self.assertEqual(self.client.get("/restaurants/").status_code, 302)

    def test_index_redirects_by_login_state(self):
        self.assertEqual(
            self.client.get("/", follow_redirects=True).request.path, "/login"
        )

        self.post("/register")
        self.post("/login")

        self.assertEqual(
            self.client.get("/", follow_redirects=True).request.path, "/home"
        )


class CsrfTestCase(unittest.TestCase):
    def test_post_without_token_is_rejected(self):
        app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            }
        )

        response = app.test_client().post(
            "/register",
            data={"username": "alice", "password": "password1"},
            follow_redirects=True,
        )

        self.assertIn("頁面已過期", response.get_data(as_text=True))
        with app.app_context():
            self.assertEqual(db.session.scalars(db.select(User)).all(), [])


if __name__ == "__main__":
    unittest.main()
