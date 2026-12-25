import json
import re
import unittest
from html import unescape
from pathlib import Path
from string import Formatter

from app import create_app
from app.models import PRICE_LEVELS, VISIBILITY_LABELS
from app.osm import AMENITIES
from app.picker import DISTANCE_OPTIONS
from app.restaurants import LABELS, SCOPE_LABELS, SHARE_MESSAGES
from app.translations import ENGLISH, SCRIPT_ENGLISH

APP = Path(__file__).resolve().parent.parent / "app"
CHINESE = re.compile(r"[\u3001-\u303f\u4e00-\u9fff\uff00-\uffef]")
# t('text') or t("text"), with an optional context right after the text.
CALL = re.compile(
    r"""(?<![\w.])t\(\s*(['"])(.+?)\1(?:,\s*context=['"](\w+)['"])?""", re.S
)
# Texts passed to t() through a variable.
LABEL_DICTS = (
    PRICE_LEVELS,
    VISIBILITY_LABELS,
    AMENITIES,
    DISTANCE_OPTIONS,
    LABELS,
    SCOPE_LABELS,
    SHARE_MESSAGES,
)


def calls(source):
    return {
        f"{text}|{context}" if context else text
        for _, text, context in CALL.findall(source)
    }


def read(path):
    return path.read_text(encoding="utf-8")


def fields(text):
    return {name for _, name, _, _ in Formatter().parse(text) if name}


def without_comments(source):
    source = re.sub(r"\{#.*?#\}|/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"(^|\s)//\s.*", "", source)


class TranslationTableTestCase(unittest.TestCase):
    def test_every_text_has_an_english_entry(self):
        for path in [*APP.glob("*.py"), *APP.glob("templates/*.html")]:
            if path.name in ("i18n.py", "translations.py"):
                continue
            with self.subTest(file=path.name):
                self.assertEqual(calls(read(path)) - ENGLISH.keys(), set())
        for labels in LABEL_DICTS:
            self.assertEqual(set(labels.values()) - ENGLISH.keys(), set())

    def test_every_script_text_is_sent_to_the_browser(self):
        sources = [
            read(path) for path in APP.glob("static/*.js") if path.name != "i18n.js"
        ]
        for path in APP.glob("templates/*.html"):
            for script in re.findall(r"<script>(.*?)</script>", read(path), re.S):
                sources.append(script)
        found = set().union(*(calls(source) for source in sources))

        self.assertIn("搜尋中…", found)
        self.assertEqual(found - SCRIPT_ENGLISH.keys(), set())

    def test_no_unwrapped_chinese_in_templates_and_scripts(self):
        for path in [*APP.glob("templates/*.html"), *APP.glob("static/*.js")]:
            if path.name == "_language.html":
                continue  # 中文 on the button is never translated
            source = CALL.sub("", without_comments(read(path)))
            # The name of the installed app stays Chinese (app/pwa.py).
            source = source.replace('app-title" content="美食地圖"', "")
            with self.subTest(file=path.name):
                self.assertEqual(CHINESE.findall(source), [])

    def test_placeholders_match(self):
        for key, english in ENGLISH.items():
            with self.subTest(key=key):
                if isinstance(english, tuple):
                    self.assertEqual(len(english), 2)
                for text in english if isinstance(english, tuple) else (english,):
                    self.assertEqual(fields(text), fields(key))
                    self.assertIsNone(CHINESE.search(text))

    def test_confirm_texts_have_no_straight_quotes(self):
        # They sit inside confirm('...') in an HTML attribute.
        for key in ENGLISH:
            if key.startswith("確定要"):
                self.assertNotRegex(ENGLISH[key], "['\"\\\\]")


class LanguageTestCase(unittest.TestCase):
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

    def switch(self, language="en", target="/login", client=None):
        return (client or self.client).post(
            "/language", data={"language": language, "next": target}
        )

    def login(self, username="alice", client=None):
        client = client or self.client
        data = {"username": username, "password": "password1"}
        client.post("/register", data=data)
        client.post("/login", data=data)

    def html(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def test_chinese_is_the_default(self):
        html = self.client.get(
            "/login", headers={"Accept-Language": "en-US"}
        ).get_data(as_text=True)

        self.assertIn('<html lang="zh-Hant">', html)
        self.assertIn("<h1>登入</h1>", html)
        self.assertIn(">English</button>", html)
        self.assertNotIn("i18n-texts", html)

    def test_switch_to_english_and_back(self):
        response = self.switch(target="/register")
        self.assertEqual(response.location, "/register")
        html = self.html("/register")
        self.assertIn('<html lang="en">', html)
        self.assertIn("<h1>Sign up</h1>", html)
        self.assertIn(">中文</button>", html)

        self.switch("zh")
        self.assertIn("<h1>註冊</h1>", self.html("/register"))

    def test_choice_survives_login_and_logout(self):
        self.switch()
        self.login()
        self.assertIn("What to eat today?", self.html("/home"))
        self.client.post("/logout")
        self.assertIn("<h1>Log in</h1>", self.html("/login"))

    def test_unknown_language_is_refused(self):
        self.assertEqual(self.switch("fr").status_code, 400)
        self.assertEqual(self.client.post("/language").status_code, 400)
        self.assertIsNone(self.client.get_cookie("language"))

    def test_unknown_cookie_means_chinese(self):
        self.client.set_cookie("language", "fr")
        self.assertIn("<h1>登入</h1>", self.html("/login"))

    def test_never_redirects_to_another_site(self):
        for target in ("https://evil.example/", "//evil.example", "/\\evil.example", ""):
            with self.subTest(target=target):
                self.assertEqual(self.switch(target=target).location, "/")

    def test_button_keeps_search_and_filters(self):
        self.login()
        html = unescape(self.html("/restaurants/?scope=public&q=a"))
        self.assertIn('name="next" value="/restaurants/?scope=public&q=a"', html)

    def test_bar_has_the_same_buttons_in_both_languages(self):
        self.login()
        pattern = r'<(?:a|form|button)\b[^>]*?(?:href|action|class)="([^"]*)"'
        bars = []
        for language in ("zh", "en"):
            self.switch(language)
            bar = re.search(r"<header.*?</header>", self.html("/home"), re.S)[0]
            bars.append(re.findall(pattern, bar))
            # The language button is the last one, right after logging out.
            self.assertLess(bar.index('action="/logout"'), bar.index("/language"))

        self.assertGreater(len(bars[0]), 10)
        self.assertEqual(bars[0], bars[1])

    def test_settings_error_page_returns_to_settings(self):
        # /settings/username only accepts POST, so it cannot be the way back.
        self.login()
        html = self.client.post("/settings/username", data={"username": ""}).get_data(
            as_text=True
        )
        self.assertIn('name="next" value="/settings"', html)

    def test_messages_are_translated(self):
        self.switch()
        response = self.client.post("/login", data={"username": "x", "password": "y"})
        self.assertIn("Wrong username or password", response.get_data(as_text=True))

    def test_user_text_is_still_escaped(self):
        self.switch()
        self.login()
        html = self.html("/friends?q=<b>{x}")
        self.assertIn("No users match “&lt;b&gt;{x}”", html)

    def test_script_texts_are_valid_json(self):
        self.switch()
        html = self.html("/login")
        data = re.search(r'id="i18n-texts">(.*?)</script>', html, re.S)[1]
        self.assertEqual(json.loads(data)["搜尋中…"], "Searching…")

    def test_english_pages_have_no_chinese(self):
        other = self.app.test_client()
        self.login("bob", other)  # user 1
        self.login("alice")  # user 2
        self.switch()
        shared = {
            "name": "Noodles",
            "address": "Main St",
            "visibility": "public",
            "price_level": "1",
            "stars": "4",
            "item_name": ["a", "b", "c", "d"],
            "item_price": ["1", "2", "3", ""],
        }
        other.post("/restaurants/new", data=shared)  # restaurant 1
        own = {**shared, "visibility": "friends", "latitude": "24", "longitude": "121"}
        self.client.post("/restaurants/new", data=own)  # restaurant 2
        pages = [
            "/home",
            *(f"/restaurants/?scope={scope}" for scope in SCOPE_LABELS),
            "/restaurants/?q=nothing",
            "/restaurants/1",
            "/restaurants/2",
            "/restaurants/2/edit",
            "/restaurants/new",
            "/restaurants/pick",
            "/restaurants/pick?draw=1&scope=public&count=3&price=1",
            "/restaurants/pick?draw=1&distance=500",
            "/nearby/",
            "/friends?q=bob",
            "/friends?q=nobody",
            "/users/1",
            "/users/2",
            "/settings",
        ]
        self.assert_no_chinese(pages)

        self.client.post("/users/1/friend-request")
        self.assert_no_chinese(["/friends"])
        other.post("/users/2/friend-request/accept")
        self.assert_no_chinese(["/friends", "/users/1", "/restaurants/?scope=friends"])

        self.client.post("/logout")
        self.assert_no_chinese(["/login", "/register", "/users/1"])

    def assert_no_chinese(self, pages):
        for path in pages:
            with self.subTest(path=path):
                html = self.html(path).replace(">中文</button>", "")
                html = html.replace('app-title" content="美食地圖"', "")
                html = re.sub(r"<script>.*?</script>", "", html, flags=re.S)
                self.assertEqual(CHINESE.findall(html), [])


if __name__ == "__main__":
    unittest.main()
