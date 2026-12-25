import io
import unittest
from datetime import datetime, timedelta, timezone

from PIL import Image

from app import create_app

ICON_LINK = '<link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">'
MANIFEST_LINK = '<link rel="manifest" href="/manifest.webmanifest">'
TITLE = '<meta name="apple-mobile-web-app-title" content="美食地圖">'


class PwaTestCase(unittest.TestCase):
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

    def login(self):
        data = {"username": "alice", "password": "password1"}
        self.client.post("/register", data=data)
        return self.client.post("/login", data=data)

    def image(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        data = response.get_data()
        response.close()
        return Image.open(io.BytesIO(data))

    def test_manifest_works_without_login(self):
        response = self.client.get("/manifest.webmanifest")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/manifest+json")
        manifest = response.get_json()
        self.assertEqual(manifest["name"], "美食地圖")
        self.assertEqual(manifest["short_name"], "美食地圖")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["scope"], "/")

    def test_manifest_icons_have_the_listed_size(self):
        icons = self.client.get("/manifest.webmanifest").get_json()["icons"]

        self.assertEqual([icon["sizes"] for icon in icons], ["192x192", "512x512"])
        for icon in icons:
            with self.subTest(icon=icon["src"]):
                width, height = self.image(icon["src"]).size
                self.assertEqual(f"{width}x{height}", icon["sizes"])

    def test_iphone_icon_is_opaque(self):
        image = self.image("/static/icons/apple-touch-icon.png")

        self.assertEqual(image.size, (180, 180))
        self.assertEqual(image.mode, "RGB")  # iPhone shows transparency as black

    def test_every_page_links_the_app_files(self):
        pages = ["/login", "/register"]
        self.login()
        pages += ["/home", "/restaurants/", "/friends", "/settings"]

        for path in pages:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                for tag in (ICON_LINK, MANIFEST_LINK, TITLE):
                    self.assertEqual(html.count(tag), 1)

    def test_login_lasts_31_days(self):
        self.login()

        expires = self.client.get_cookie("session").expires
        self.assertIsNotNone(expires)
        left = expires - datetime.now(timezone.utc)
        self.assertAlmostEqual(left, timedelta(days=31), delta=timedelta(minutes=5))

    def test_failed_login_does_not_start_a_long_session(self):
        self.client.post("/login", data={"username": "nobody", "password": "password1"})

        self.assertIsNone(self.client.get_cookie("session").expires)


if __name__ == "__main__":
    unittest.main()
