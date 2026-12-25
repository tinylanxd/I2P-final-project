import re
import unittest

from app import create_app

MEDIA = "@media (max-width: 600px)"
VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'
LINK_SELECTORS = [
    ".toolbar a",
    ".top a",
    ".card p a",
    ".profile > a",
    ".item h2 a",
    '.item p > a[target="_blank"]',
]
LOGGED_OUT_PAGES = ["/login", "/register"]
LOGGED_IN_PAGES = [
    "/friends",
    "/home",
    "/restaurants/",
    "/restaurants/new",
    "/restaurants/1",
    "/restaurants/1/edit",
    "/restaurants/pick",
    "/users/1",
    "/settings",
]


def parse_rules(css):
    """Turn CSS text into {selector: declarations}, splitting selector lists."""
    rules = {}
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for selector in selectors.split(","):
            selector = " ".join(selector.split())
            rules[selector] = rules.get(selector, "") + " " + " ".join(body.split())
    return rules


class MobileLayoutTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )

    def css_parts(self):
        """Return (text, desktop, phone, after) of style.css as raw text parts."""
        response = self.app.test_client().get("/static/style.css")
        self.assertEqual(response.status_code, 200)
        text = response.get_data(as_text=True)
        response.close()
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        desktop, _, rest = text.partition(MEDIA)
        # rest is "<spaces>{ phone rules }<anything after the block>"
        start = rest.index("{")
        depth = 0
        for end, char in enumerate(rest[start:], start):
            depth += char == "{"
            depth -= char == "}"
            if depth == 0:
                break
        phone = rest[start + 1 : end]
        return text, desktop, phone, rest[end + 1 :]

    def logged_in_client(self, username):
        client = self.app.test_client()
        data = {"username": username, "password": "password1"}
        client.post("/register", data=data)
        client.post("/login", data=data)
        return client

    def test_one_media_block_and_it_is_last(self):
        text, _, phone, after = self.css_parts()

        self.assertEqual(text.count(MEDIA), 1)
        self.assertEqual(after.strip(), "")
        self.assertTrue(phone.strip())

    def test_phone_rules(self):
        _, _, phone, _ = self.css_parts()
        rules = parse_rules(phone)

        for selector in ["button", "a.button"] + LINK_SELECTORS:
            with self.subTest(selector=selector):
                self.assertIn("min-height: 44px", rules[selector])
        self.assertIn("grid-template-columns: 1fr auto", rules[".menu-row"])
        self.assertIn(
            "grid-column: 1 / -1", rules['.menu-row input[name="item_name"]']
        )
        self.assertIn("flex-basis: 100%", rules[".review-form select"])
        self.assertIn("margin-top: 16px", rules[".card"])

    def test_desktop_rules(self):
        _, desktop, _, _ = self.css_parts()
        rules = parse_rules(desktop)

        self.assertIn("overflow-wrap: anywhere", rules[".item"])
        self.assertIn("overflow-wrap: anywhere", rules[".card"])
        for selector, body in rules.items():
            with self.subTest(selector=selector):
                self.assertNotIn("min-height: 44px", body)
        self.assertEqual(len(re.findall(r"^\.check\s*\{", desktop, re.MULTILINE)), 1)

    def test_viewport_meta_on_every_page(self):
        for path in LOGGED_OUT_PAGES:
            with self.subTest(path=path):
                response = self.app.test_client().get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_data(as_text=True).count(VIEWPORT), 1)

        client = self.logged_in_client("alice")
        # restaurant 1
        client.post(
            "/restaurants/new", data={"name": "拉麵店", "address": "測試路 1 號"}
        )
        for path in LOGGED_IN_PAGES:
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_data(as_text=True).count(VIEWPORT), 1)


if __name__ == "__main__":
    unittest.main()
