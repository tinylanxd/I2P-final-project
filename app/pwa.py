"""Lets the site be installed as a home-screen app (a web app manifest).

On iPhone: open the site in Safari, then Share > Add to Home Screen.
The icons in static/icons/ are drawn by tools/make_icons.py.
"""

from flask import Blueprint, jsonify, url_for

bp = Blueprint("pwa", __name__)

APP_NAME = "美食地圖"
BACKGROUND = "#fafaf9"  # --bg in static/style.css
ICON_SIZES = (192, 512)


@bp.get("/manifest.webmanifest")
def manifest():
    response = jsonify(
        id="/",
        name=APP_NAME,
        short_name=APP_NAME,
        lang="zh-Hant",
        start_url="/",
        scope="/",
        display="standalone",
        background_color=BACKGROUND,
        theme_color=BACKGROUND,
        icons=[
            {
                "src": url_for("static", filename=f"icons/icon-{size}.png"),
                "sizes": f"{size}x{size}",
                "type": "image/png",
            }
            for size in ICON_SIZES
        ],
    )
    response.mimetype = "application/manifest+json"
    return response
