"""操作真實網站並擷取影片需要的每個畫面。用法：python capture.py zh|en http://127.0.0.1:PORT [pick swipe near new friends]（不寫就全部重拍）"""
import asyncio, json, sys
from pathlib import Path
from playwright.async_api import async_playwright

LANG, B = sys.argv[1], sys.argv[2]
OUT = Path(__file__).parent / "shots" / LANG
OUT.mkdir(parents=True, exist_ok=True)
META = {}

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome")
        c = await b.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2, is_mobile=True,
            has_touch=True, locale="en-US" if LANG == "en" else "zh-TW", permissions=["geolocation"],
            geolocation={"latitude": 24.7961, "longitude": 120.9967}, reduced_motion="reduce")
        c.set_default_timeout(15000)
        await c.add_cookies([{"name": "language", "value": LANG, "url": B}])
        pg = await c.new_page()
        for _ in range(40):
            try: await pg.goto(B + "/login"); break
            except Exception: await asyncio.sleep(.5)
        await pg.fill("[name=username]", "demo"); await pg.fill("[name=password]", "demo")
        await pg.click("form:has([name=password]) button:not([type=button])"); await pg.wait_for_url("**/home")

        async def shot(g, n, maxh=2400):
            await g.evaluate("document.activeElement && document.activeElement.blur()")
            h = await g.evaluate("document.documentElement.scrollHeight")
            await g.screenshot(path=OUT / f"{n}.png", full_page=True, clip={"x": 0, "y": 0, "width": 390, "height": min(h, maxh)})
        async def box(g, key, sel, nth=0):
            META[key] = await g.locator(sel).nth(nth).evaluate("e=>{const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+scrollY+r.height/2,r.y+scrollY,r.height]}")

        async def pick():
            g = await c.new_page(); await g.goto(B + "/restaurants/pick")
            await shot(g, "pick0"); await box(g, "distance", "#distance"); await box(g, "draw", "#pick-button")
            await g.select_option("#distance", "1000"); await shot(g, "pick1")
            for _ in range(20):
                await g.click("#pick-button"); await g.wait_for_selector(".pick-result"); await g.wait_for_load_state()
                if "太河拉麵" in await g.locator(".pick-result").inner_text(): break
            else: raise RuntimeError("沒抽到")
            await shot(g, "result"); await box(g, "resultCard", ".pick-result")
        async def swipe():
            g = await c.new_page(); mine = "My restaurants" if LANG == "en" else "我的餐廳"
            for _ in range(80):
                await g.goto(B + "/home")
                t = await g.locator(".swipe-card article").all_text_contents()
                if len(t) > 2 and not any(mine in x for x in t[:2]): break
            else: raise RuntimeError("首頁卡片不合")
            for k in range(2):
                x = await g.locator(".swipe-card:visible article").first.bounding_box()
                sx, sy = 50, x["y"] + x["height"] - 8
                await g.mouse.move(sx, sy); await g.mouse.down()
                for i in range(21):
                    await g.mouse.move(sx + i * 16, sy)
                    await g.screenshot(path=OUT / f"swipe{k}_{i:02}.png")
                await g.mouse.up(); await g.wait_for_timeout(700)
            await g.screenshot(path=OUT / "swipe_end.png")
        async def near():
            g = await c.new_page(); await g.goto(B + "/nearby"); await shot(g, "near0"); await box(g, "search", "#nearby-search")
            for _ in range(3):
                await g.click("#nearby-search")
                await g.wait_for_function("!document.querySelector('#nearby-search').disabled", timeout=45000)
                if await g.locator("#nearby-list article").count(): break
            else: raise RuntimeError(await g.inner_text("#nearby-status"))
            await shot(g, "near1"); await box(g, "firstNear", "#nearby-list article")
        async def new():
            g = await c.new_page(); await g.goto(B + "/restaurants/new"); await shot(g, "new0")
            await box(g, "name", "[name=name]"); await box(g, "category", "[name=category]"); await box(g, "address", "[name=address]")
            name = "日荃蒸餃"
            for i in range(1, 5):
                await g.fill("[name=name]", name[:i]); await shot(g, f"new{i}")
            await g.fill("[name=category]", "Dumplings" if LANG == "en" else "蒸餃"); await shot(g, "new5")
            await g.fill("[name=address]", "17 Jianxin Rd., East Dist., Hsinchu" if LANG == "en" else "新竹市東區建新路 17 號"); await shot(g, "new6")
            submit = "form.card.wide > button:not([type=button])"
            await box(g, "submit", submit); await g.click(submit)
            await g.wait_for_url("**/restaurants/"); await shot(g, "list")
            await g.get_by_text(name).first.evaluate("e=>e.scrollIntoView()")
            META["saved"] = await g.get_by_text(name).first.evaluate("e=>{const r=e.closest('article').getBoundingClientRect();return [r.x+r.width/2,r.y+scrollY+r.height/2,r.y+scrollY,r.height]}")
        async def friends():
            g = await c.new_page(); await g.goto(B + "/restaurants/pick?scope=friends"); await g.select_option("[name=count]", "3")
            await shot(g, "friends0"); await box(g, "friend", "input[name=friend]")
            await g.locator("input[name=friend]").first.check(); await shot(g, "friends1"); await box(g, "drawFriends", "#pick-button")
            await g.click("#pick-button"); await g.wait_for_selector(".pick-result"); await shot(g, "friends2")
            for i in range(3): await box(g, f"fr{i}", ".pick-result", i)
        parts = {"pick": pick, "swipe": swipe, "near": near, "new": new, "friends": friends}
        names = sys.argv[3:] or list(parts)
        r = await asyncio.gather(*(parts[n]() for n in names), return_exceptions=True)
        for n, x in zip(names, r): print(LANG, n, "OK" if x is None else repr(x))
        f = OUT / "meta.js"  # 只重拍部分畫面時，保留其他畫面的位置
        old = json.loads(f.read_text(encoding="utf-8").split("=", 1)[1]) if f.exists() else {}
        f.write_text("window.META=" + json.dumps({**old, **META}), encoding="utf-8")
        await b.close()

asyncio.run(main())
