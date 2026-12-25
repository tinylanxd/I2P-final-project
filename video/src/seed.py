"""建立拍攝用資料庫：清大附近的真實店家（店名、位置取自 OpenStreetMap，2026-12-25 查詢）。

真實店家不放評分、菜單和價位，因為沒有可靠來源。
用法（在專案根目錄，先設定 DATABASE_URL 指向新的資料庫）：python video/src/seed.py zh|en
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Friendship, Restaurant, User, db

# 擁有者、店名、分類（中、英）、地址（中、英）、緯度、經度
from stores import STORES

en = sys.argv[1] == "en"
with create_app().app_context():
    users = {}
    for name, zh_nick, en_nick in [("demo", "小清", "Alex"), ("foodie", "清大吃貨", "Foodie")]:
        users[name] = User(username=name, nickname=en_nick if en else zh_nick,
                           password_hash=generate_password_hash("demo"))
    db.session.add_all(users.values())
    db.session.flush()
    db.session.add(Friendship.of(users["demo"].id, users["foodie"].id))
    for owner, name, cat_zh, cat_en, addr_zh, addr_en, lat, lng in STORES:
        db.session.add(Restaurant(owner=users[owner], name=name, category=cat_en if en else cat_zh,
                                  address=addr_en if en else addr_zh, is_public=True,
                                  latitude=lat, longitude=lng))
    db.session.commit()
    print("ok", sys.argv[1])
