"""Draw the app icon (a map pin with a fork) into app/static/icons/.

    .venv\\Scripts\\python tools/make_icons.py

Only needed after changing the drawing below; the PNG files are in Git.
"""

from pathlib import Path

from PIL import Image, ImageDraw

ICONS = Path(__file__).resolve().parent.parent / "app" / "static" / "icons"
# iPhone uses the 180 px file; the manifest lists the other two (see app/pwa.py).
FILES = {"apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512}
NAVY = "#1f2d5c"  # --accent in style.css
WHITE = "#ffffff"
CANVAS = 1024  # drawn large, then scaled down for smooth edges


def draw_icon():
    # No transparency or rounded corners: iPhone rounds the corners itself.
    image = Image.new("RGB", (CANVAS, CANVAS), NAVY)
    draw = ImageDraw.Draw(image)

    # The pin: a circle and a triangle that touches it at its tangent points.
    draw.ellipse((242, 160, 782, 700), fill=WHITE)
    draw.polygon([(296, 592), (728, 592), (512, 880)], fill=WHITE)

    # The fork: three tines, the part that joins them, and the handle.
    for x in (428, 512, 596):
        draw.rounded_rectangle((x - 18, 260, x + 18, 440), radius=18, fill=NAVY)
    draw.rounded_rectangle(
        (410, 395, 614, 485), radius=70, fill=NAVY, corners=(False, False, True, True)
    )
    draw.rounded_rectangle((488, 450, 536, 640), radius=24, fill=NAVY)
    return image


def main():
    ICONS.mkdir(parents=True, exist_ok=True)
    icon = draw_icon()
    for name, size in FILES.items():
        icon.resize((size, size), Image.Resampling.LANCZOS).save(ICONS / name, optimize=True)
        print(ICONS / name)


if __name__ == "__main__":
    main()
