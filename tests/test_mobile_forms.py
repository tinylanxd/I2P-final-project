import re
import unittest

from app import create_app

USERNAME_ATTRS = ['autocapitalize="none"', 'autocorrect="off"', 'spellcheck="false"']


class MobileFormsTestCase(unittest.TestCase):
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
        data = {"username": "alice", "password": "password1"}
        self.alice.post("/register", data=data)
        self.alice.post("/login", data=data)

    def html(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def check_username(self, client, path):
        html = self.html(client, path)
        match = re.search(r'<input[^>]*name="username"[^>]*>', html)
        self.assertIsNotNone(match, path)
        for attr in USERNAME_ATTRS:
            self.assertIn(attr, match.group(0), path)

    def test_username_input_on_login_and_register(self):
        anonymous = self.app.test_client()
        for path in ["/login", "/register"]:
            with self.subTest(path=path):
                self.check_username(anonymous, path)

    def test_username_input_on_settings(self):
        self.check_username(self.alice, "/settings")

    def test_search_input_asks_for_search_key(self):
        for scope in ["mine", "public", "favorites"]:
            with self.subTest(scope=scope):
                html = self.html(self.alice, f"/restaurants/?scope={scope}")
                match = re.search(r'<input[^>]*name="q"[^>]*>', html)
                self.assertIsNotNone(match)
                self.assertIn('enterkeyhint="search"', match.group(0))


if __name__ == "__main__":
    unittest.main()
