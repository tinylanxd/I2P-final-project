import re
import unittest

from app import create_app

NAV = 'class="site-nav"'
# Everything the shared button bar links to. The pick link may carry ?scope=...
NAV_LINKS = [
    'href="/home"',
    'href="/restaurants/?scope=mine"',
    'href="/restaurants/?scope=public"',
    'href="/restaurants/?scope=favorites"',
    'href="/restaurants/new"',
    'href="/restaurants/pick',
    'href="/nearby/"',
    'href="/users/1"',
    'action="/logout"',
]
LOGGED_IN_PAGES = [
    "/home",
    "/restaurants/",
    "/restaurants/?scope=public",
    "/restaurants/?scope=favorites",
    "/restaurants/new",
    "/restaurants/1",
    "/restaurants/1/edit",
    "/restaurants/pick",
    "/nearby/",
    "/users/1",
    "/users/2",
    "/settings",
]


class NavTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.alice = self.logged_in_client("alice")  # user 1
        self.logged_in_client("bob")  # user 2, for viewing someone else's profile
        # restaurant 1
        self.alice.post(
            "/restaurants/new", data={"name": "拉麵店", "address": "測試路 1 號"}
        )

    def logged_in_client(self, username):
        client = self.app.test_client()
        data = {"username": username, "password": "password1"}
        client.post("/register", data=data)
        client.post("/login", data=data)
        return client

    def html(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def current(self, html):
        """Labels of the bar buttons marked as the current page."""
        return re.findall(r'aria-current="page">([^<]+)</a>', html)

    def test_home_shows_recommendations(self):
        response = self.alice.get("/home")

        self.assertEqual(response.status_code, 200)
        self.assertIn("今天吃什麼？", response.get_data(as_text=True))

    def test_bar_is_on_every_logged_in_page(self):
        for path in LOGGED_IN_PAGES:
            with self.subTest(path=path):
                html = self.html(self.alice, path)
                self.assertEqual(html.count(NAV), 1)
                for link in NAV_LINKS:
                    self.assertIn(link, html)

    def test_bar_comes_before_flash_messages(self):
        response = self.alice.post(
            "/restaurants/new",
            data={"name": "咖啡店", "address": "測試路 1 號"},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)

        self.assertLess(html.index(NAV), html.index("已新增餐廳"))

    def test_bar_is_hidden_when_logged_out(self):
        anonymous = self.app.test_client()

        for path in ["/login", "/register", "/users/1"]:
            with self.subTest(path=path):
                self.assertNotIn(NAV, self.html(anonymous, path))

    def test_bar_is_hidden_on_login_and_register_when_logged_in(self):
        for path in ["/login", "/register"]:
            with self.subTest(path=path):
                self.assertNotIn(NAV, self.html(self.alice, path))

    def test_current_page_is_marked(self):
        for path, expected in [
            ("/home", ["首頁"]),
            ("/restaurants/", ["我的餐廳"]),
            ("/restaurants/?scope=public", ["公用餐廳"]),
            ("/restaurants/?scope=favorites", ["♥ 我的收藏"]),
            ("/restaurants/?scope=unknown", ["我的餐廳"]),
            ("/restaurants/new", ["＋ 新增餐廳"]),
            ("/restaurants/pick", ["🎲 隨機抽一間"]),
            ("/restaurants/pick?scope=public", ["🎲 隨機抽一間"]),
            ("/nearby/", ["📍 附近餐廳"]),
            ("/restaurants/1", []),
            ("/restaurants/1/edit", []),
            ("/users/1", []),
            ("/settings", []),
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.current(self.html(self.alice, path)), expected)

    def test_pick_button_keeps_the_list_scope(self):
        self.assertIn(
            'href="/restaurants/pick?scope=public"',
            self.html(self.alice, "/restaurants/?scope=public"),
        )
        self.assertIn('href="/restaurants/pick"', self.html(self.alice, "/restaurants/1"))

    def test_menu_toggle_is_on_every_logged_in_page(self):
        for path in LOGGED_IN_PAGES:
            with self.subTest(path=path):
                html = self.html(self.alice, path)
                tags = re.findall(r'<button[^>]*class="secondary nav-toggle"[^>]*>[^<]*', html)
                self.assertEqual(len(tags), 1)
                for part in ['type="button"', 'aria-controls="nav-menu"',
                             'aria-expanded="false"', "☰ 選單"]:
                    self.assertIn(part, tags[0])
                self.assertEqual(html.count('id="nav-menu"'), 1)

    def test_menu_holds_every_link(self):
        for path in LOGGED_IN_PAGES:
            with self.subTest(path=path):
                html = self.html(self.alice, path)
                menu = html.index('id="nav-menu"')
                self.assertLess(html.index("nav-toggle"), menu)
                inside = html[menu : html.index("</header>")]
                for link in NAV_LINKS:
                    self.assertIn(link, inside)

    def test_nav_script_is_loaded_with_defer(self):
        for path in LOGGED_IN_PAGES:
            with self.subTest(path=path):
                html = self.html(self.alice, path)
                self.assertEqual(
                    len(re.findall(r'<script src="/static/nav\.js" defer[ >]', html)), 1
                )
                self.assertLess(html.index("classList.add('nav-js')"), html.index(NAV))
        response = self.alice.get("/static/nav.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("aria-expanded", response.get_data(as_text=True))
        response.close()

    def test_menu_toggle_is_hidden_when_logged_out(self):
        anonymous = self.app.test_client()
        pages = [(anonymous, p) for p in ["/login", "/register", "/users/1"]]
        pages += [(self.alice, p) for p in ["/login", "/register"]]

        for client, path in pages:
            with self.subTest(path=path):
                html = self.html(client, path)
                for word in ["nav-toggle", "nav.js", "nav-js"]:
                    self.assertNotIn(word, html)

    def css_parts(self):
        """Return (desktop rules, collapsed menu rules) of style.css as {selector: declarations}."""
        response = self.app.test_client().get("/static/style.css")
        text = response.get_data(as_text=True)
        response.close()
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        desktop, _, rest = text.partition("@media (max-width: 1080px)")
        rest, _, _ = rest.partition("@media (max-width: 600px)")
        phone = rest[rest.index("{") + 1 : rest.rindex("}")]

        def parse(css):
            rules = {}
            for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
                for selector in selectors.split(","):
                    selector = " ".join(selector.split())
                    rules[selector] = rules.get(selector, "") + " " + " ".join(body.split())
            return rules

        return parse(desktop), parse(phone)

    def test_toggle_shows_only_below_1080px(self):
        desktop, phone = self.css_parts()

        self.assertIn("display: none", desktop[".nav-toggle"])
        # On desktop the bar itself does the layout and the wrapper is not a box.
        for part in ["display: flex", "justify-content: space-between"]:
            self.assertIn(part, desktop[".site-nav"])
        self.assertIn("display: contents", desktop[".nav-menu"])
        self.assertIn("flex-direction: column", phone[".nav-menu"])
        self.assertIn("display: inline-flex", phone[".nav-js .nav-toggle"])
        self.assertIn(
            "display: none", phone[".nav-js .site-nav:not(.open) .nav-menu"]
        )


if __name__ == "__main__":
    unittest.main()
