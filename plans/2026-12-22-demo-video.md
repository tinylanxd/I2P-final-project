# Final demo video plan: 美食地圖

**Assumed:** about 3 minutes, Mandarin voice-over with subtitles, 1080p screen recording. The repo has no video requirements, so please correct these.

**Story:** "今天吃什麼?" One user goes from not knowing where to eat to picking a place with a friend.

## Scenes
1. **0:00–0:15 Hook.** The problem in one sentence, then the app name and team. Log in as `demo`.
2. **0:15–0:45 Home swipe.** Swipe right to save, left to hide. Say that higher-rated places appear more often. Open 我的餐廳 to show a saved public place.
3. **0:45–1:10 Add a restaurant.** Enter a name, price level, two menu items, stars and 好友可見. Cut the typing. Finish on its detail page.
4. **1:10–1:35 附近餐廳.** Search real OpenStreetMap data within 1.5 km, tick 只顯示營業中, add one result.
5. **1:35–2:00 Friends.** Account `amy` sends a request; `demo` sees the badge and accepts. `amy` can now see the restaurant from scene 3.
6. **2:00–2:30 Group pick (climax).** 🎲 with 和好友一起, tick `foodie`, 3 places, within 3 公里. Draw twice.
7. **2:30–2:50 How it works.** One slide: Flask + SQLAlchemy + SQLite, browser location, OpenStreetMap, 379 passing tests. Mention that location stays in the session, not the database.
8. **2:50–3:00 Close.** Phone shot of the site through the `share.py` link, then team credits.

## Setup before recording
- Use a new database, `instance/video.db`. Your `demo.db` and `app.db` predate the friends feature, and re-seeding skips a database that already has `demo`.
- In PowerShell: `$env:DATABASE_URL='sqlite:///video.db'`, then `.venv\Scripts\python -m flask --app run seed-demo`, then `.venv\Scripts\python run.py`.
- Register `amy` beforehand. Use two separate Chrome profiles, one for `demo` and one for `amy`.
- Set Chrome DevTools > Sensors to 24.796, 120.997 (near 清大) in the `demo` profile. Keep DevTools open in a separate window, outside the recording.
- Browser zoom 125%, notifications off, bookmarks bar hidden.

## Recording and editing
- Rehearse once, then record each scene as its own clip and add the voice-over afterwards.
- Home cards and draws are random: use 換一批 until a 公用餐廳 card shows, and keep the best take.
- Record scene 4 early: the map service can be down, so a good take is the backup.
- For scene 8, `share.py` uses the old `demo.db`. Film only the login and home pages, hide the URL and QR code, and close the tunnel afterwards.
- Final check: length, readable text on a phone, audio level, no private data visible.

## Please decide
- What are the required length, language, format and deadline? Must every member speak or appear?
- Who takes which scenes? Suggestion: each member presents the features they built.
- After approval, should I write the full voice-over script, prepare `video.db`, or both? No code changes are planned.
