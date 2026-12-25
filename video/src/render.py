"""把 film.html 逐格輸出成 MP4（1920×1080、30 fps、無聲）。
用法：python render.py zh|en 輸出.mp4，或 python render.py zh|en 檢查圖.png 秒數 秒數 …（只輸出指定時間）
需要：playwright（使用已安裝的 Chrome）、imageio-ffmpeg、pillow。"""
import asyncio, io, subprocess, sys, tempfile
from pathlib import Path
import imageio_ffmpeg
from PIL import Image
from playwright.async_api import async_playwright

LANG, DEST, TIMES = sys.argv[1], sys.argv[2], [float(x) for x in sys.argv[3:]]
URL = (Path(__file__).parent / "film.html").resolve().as_uri() + "?lang=" + LANG
FPS, SECONDS, PAGES = 30, 45, 4

async def main(tmp):
    async with async_playwright() as p:
        async def work(times, save):
            b = await p.chromium.launch(channel="chrome")
            g = await b.new_page(viewport={"width": 1920, "height": 1080})
            g.on("pageerror", lambda e: print("PAGE ERROR", e))
            await g.goto(URL); await g.evaluate("window.ready")
            for i, t in times:
                await g.evaluate("t=>seek(t)", t)
                save(i, await g.screenshot(type="jpeg", quality=96))
            await b.close()
        if TIMES:
            got = {}
            await work(list(enumerate(TIMES)), got.__setitem__)
            cols = 4; sheet = Image.new("RGB", (cols * 640, -(-len(TIMES) // cols) * 360))
            for i, d in got.items():
                sheet.paste(Image.open(io.BytesIO(d)).resize((640, 360)), (i % cols * 640, i // cols * 360))
            sheet.save(DEST); return
        fr = [(i, i / FPS) for i in range(FPS * SECONDS)]; n = -(-len(fr) // PAGES)
        save = lambda i, d: (Path(tmp) / f"{i:05}.jpg").write_bytes(d)
        await asyncio.gather(*(work(fr[k * n:(k + 1) * n], save) for k in range(PAGES)))
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{tmp}/%05d.jpg",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "17", "-preset", "medium",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", DEST], check=True)

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(tmp))
