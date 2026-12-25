# I2P-final-project：美食地圖

用 Flask 寫的美食地圖網站：記錄餐廳、菜單與價格、評分和收藏，也可以把餐廳公開到公用資料庫。

**想在 iPhone 上使用？** 安裝步驟和 QR code 請看 [DEMO.md](DEMO.md)。

## 事前準備

開始之前，請先安裝下面兩個工具：

| 工具 | 版本 | 備註 |
| --- | --- | --- |
| Python | 3.11 以上（開發時使用 3.14） | Windows 安裝時請勾選「Add python.exe to PATH」 |
| Git | 近期版本即可 | 用來下載和上傳程式碼 |

確認是否安裝成功（macOS / Linux 請用 `python3`）：

```
python --version
git --version
```

Flask 等 Python 套件不用手動安裝，下一步會用 `requirements.txt` 一次裝好。

## 安裝

```
git clone https://github.com/tinylanxd/I2P-final-project.git
cd I2P-final-project
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

macOS / Linux：把 `python` 換成 `python3`，把 `.venv\Scripts\python` 換成 `.venv/bin/python`（下面的指令也一樣）。

之後 pull 下來的程式如果改了 `requirements.txt`（例如新增套件），請再執行一次上面最後一行，安裝新的套件。

## 執行

```
.venv\Scripts\python run.py
```

打開 http://127.0.0.1:5000 。不登入也能瀏覽公用餐廳；登入後會先看到首頁，從你的餐廳和公用餐廳隨機推薦幾間（評分越高越容易出現）。按 `Ctrl+C` 停止伺服器。

開發時如果想要存檔後自動重新啟動：

```
.venv\Scripts\python -m flask --app run run --debug
```

瀏覽器定位功能只能在 `127.0.0.1`、`localhost` 或 HTTPS 網站上使用。用手機連電腦的 IP 開網站時，無法取得位置。

範例帳號、範例餐廳，以及用手機或其他電腦展示的方法，請看 [DEMO.md](DEMO.md)。

## 部署到 PythonAnywhere

[PythonAnywhere](https://www.pythonanywhere.com/) 的免費帳號可以把網站放在固定網址 `https://ianlan.pythonanywhere.com`，電腦關機也能使用。下面以帳號 `ianlan` 為例；如果用別的帳號，請把 `ianlan` 換成自己的帳號名稱。

### 第一次部署

1. 註冊免費帳號。帳號名稱會出現在網址裡。
2. 在 **Consoles** 開一個 **Bash**，執行：

   ```
   git clone https://github.com/tinylanxd/I2P-final-project.git
   mkvirtualenv --python=/usr/bin/python3.13 food-map
   cd ~/I2P-final-project
   pip install -r requirements.txt
   python -m unittest tests.test_pwa tests.test_auth
   ```

   最後一行應該顯示 `OK`。這裡只跑一部分測試，因為免費帳號的 console 每天只有 100 秒 CPU 時間。
3. 到 **Web** 分頁，按 **Add a new web app**，選 **Manual configuration** 和 **Python 3.13**。
4. 在 **Virtualenv** 填入 `/home/ianlan/.virtualenvs/food-map`。
5. 打開 **WSGI configuration file**，把內容全部換成：

   ```python
   import sys

   path = "/home/ianlan/I2P-final-project"
   if path not in sys.path:
       sys.path.insert(0, path)

   from run import app as application
   ```

6. 在 **Static files** 新增一筆：URL 填 `/static/`，Directory 填 `/home/ianlan/I2P-final-project/app/static`。
7. 打開 **Force HTTPS**，再按最上面的 **Reload**。
8. 打開網址，註冊一個帳號（註冊後會自動登入），確認可以使用。

### 更新網站

在 Bash console 執行下面的指令，再到 **Web** 分頁按 **Reload**：

```
workon food-map
cd ~/I2P-final-project
git pull
pip install -r requirements.txt
```

### 注意

- 免費網站一個月會到期。每個月到 **Web** 分頁按一次 **Run until 1 month from today**，可以提早按。到期後網站會停用，再按一次並 **Reload** 就會恢復。
- 網站是公開的，知道網址的人都能註冊；公用餐廳、分享者的用戶名和評價不用登入就看得到。**不要在上面執行 `seed-demo`**，因為範例帳號的密碼寫在 [DEMO.md](DEMO.md) 裡。
- 網站有自己的資料庫 `instance/app.db`，一開始是空的，不會有你電腦上的帳號和餐廳。更新前可以到 **Files** 分頁下載一份備份。

## 切換語言（中文／英文）

登入後按頂端導覽列的「English」（手機在「☰ 選單」裡），登入和註冊頁則在右上角。再按「中文」就會切換回來。預設是中文，選擇會存在瀏覽器的 cookie 一年。使用者自己輸入的內容（例如餐廳名稱、評價）不會翻譯。

新增或修改介面文字時：

1. 用 `t()` 包住中文，例如模板寫 `{{ t('首頁') }}`，Python 寫 `t("已刪除好友 {name}", name=...)`，JavaScript 寫 `t('搜尋中…')`。
2. 在 `app/translations.py` 加上英文。JavaScript 用到的文字放在 `SCRIPT_ENGLISH`，其他放在 `ENGLISH`。

漏掉翻譯時，畫面會顯示中文，`tests/test_language.py` 也會失敗。

## 附近餐廳的備用資料

「附近餐廳」會先即時查詢 OpenStreetMap。如果查詢失敗，或等了 8 秒還沒有結果，就改用專案內的 `app/data/nearby_places.db`，畫面會顯示這份資料的儲存日期。

這份資料是清大（24.795, 120.994）周圍 5 公里的餐廳、咖啡廳和速食店。因為每次搜尋半徑 1.5 公里，所以距離中心 3.5 公里以內才能使用；在其他地方查詢失敗時，仍會顯示錯誤訊息。

資料不會自動更新。想更新時執行下面的指令（需要網路），再 commit 這個檔案。下載失敗時會保留舊檔，稍後再試即可：

```
.venv\Scripts\python tools/build_places.py
```

資料來源是 [© OpenStreetMap 貢獻者](https://www.openstreetmap.org/copyright)，以 ODbL 授權。

## 測試

```
.venv\Scripts\python -m unittest discover -s tests
```

## 資料庫與設定

- 第一次啟動時會自動建立 SQLite 資料庫 `instance/app.db`。`instance/` 資料夾不會上傳到 GitHub。
- 密碼至少要 8 個字元（以前設定的短密碼仍可登入）。同一個用戶名連續登入失敗 5 次，要等 1 分鐘才能再試；次數只存在記憶體，重新啟動網站就會歸零。
- 如果 pull 下來的程式改了資料表（例如新增欄位），請先刪除 `instance/app.db` 再啟動。舊的帳號和資料會消失。
- 可選的環境變數：
  - `DATABASE_URL`：改用其他資料庫，預設為 `sqlite:///app.db`。
  - `SECRET_KEY`：session 的加密金鑰。沒有設定時會自動產生，並存在 `instance/secret_key`。
