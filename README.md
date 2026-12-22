# I2P-final-project：美食地圖

用 Flask 寫的美食地圖網站：記錄餐廳、菜單與價格、評分和收藏，也可以把餐廳公開到公用資料庫。

**想在 iPhone 上使用？** 安裝步驟和 QR code 請看 [DEMO.md](DEMO.md)。

## 海報：給 AI 助理的填寫說明

這一節只在 `poster` 分支。海報上的**課程、組員、學號、分工**還是空白，之後才會填。使用者請你填寫時，照下面做。

| 檔案 | 用途 |
| --- | --- |
| `poster/poster.html` | 海報原始檔，只改這個 |
| `poster/poster.pdf` | 由 HTML 匯出，不要直接修改 |
| `poster/img/` | 截圖和 QR code |

### 規則

- 只在 `poster` 分支修改。沒有使用者同意，不要合併到 `main`，也不要 push。
- 只填使用者給的資料。缺的欄位留白並告訴使用者，不要猜，也不要從 Git 紀錄推測姓名或分工。
- 這個 GitHub repo 是公開的。填了姓名或學號之後，**commit 或 push 前要先問使用者**是否同意公開；不同意就只留在電腦上，不要 commit。
- 沒有被要求時，不要改動其他文字、版面和截圖。

### 步驟

1. 在 `poster/poster.html` 找到 `<div class="fields">`，把文字寫在 `<b>` 和 `</b>` 之間。同一位組員的姓名、學號、分工要在同一欄：三個「組員」依序是第 1、2、3 欄，「學號」和「分工」也是同樣的順序。

   ```html
   <span class="wide">課程：<b>課程名稱</b></span>
   <span>組員：<b>第 1 位姓名</b></span>
   ```

2. 每一格只有一行，不會自動換行。姓名、學號、分工各約 10 個中文字以內；太長時請使用者縮短，不要自己刪減。組員不是 3 位時，先問使用者版面要怎麼調整。
3. 在專案資料夾用 PowerShell 匯出 PDF（需要 Google Chrome）：

   ```powershell
   $html = (Resolve-Path poster\poster.html).Path
   $pdf = Join-Path (Split-Path $html) 'poster.pdf'
   & "$env:ProgramFiles\Google\Chrome\Application\chrome.exe" --headless=new --user-data-dir="$env:TEMP\poster-chrome" --no-pdf-header-footer --print-to-pdf="$pdf" "$html" | Out-Null
   ```

4. 打開 PDF 檢查：剛好一頁 A4、文字沒有超出底線或被切掉、QR code 還在。
5. 告訴使用者填了什麼、哪些還是空白，以及 PDF 的位置。

### 發海報前的待辦事項

完成一項就把 `[ ]` 改成 `[x]`。

- [ ] **填寫課程和組員**：用下面的提示詞範本。
- [ ] **確認「未來展望」**：海報最下面的「在地圖上直接瀏覽餐廳、和好友即時投票」是 AI 先擬的，請組員確認或換成真正的計畫。
- [ ] **更新 PythonAnywhere**：照「更新網站」一節執行 `git pull`，再按 **Reload**。海報寫了「介面可切換中文／English」，所以線上網站要有語言切換按鈕。
- [ ] **用手機測試「附近」**：在線上網站確認找得到餐廳。這個功能靠公用的 OpenStreetMap 伺服器，有時會連不上，展示前請再試一次，並準備備案（例如截圖）。

### 提示詞範本

使用者可以複製下面的文字，把【】換成自己的資料，再貼給 AI 助理。不需要的行可以刪掉。

**填寫課程和組員：**

```
請切換到 poster 分支，照 README.md 的「海報：給 AI 助理的填寫說明」填寫海報，並重新匯出 PDF。

課程：【課程名稱】
組員 1：【姓名】／【學號】／【分工，10 字以內】
組員 2：【姓名】／【學號】／【分工，10 字以內】
組員 3：【姓名】／【學號】／【分工，10 字以內】

是否可以把姓名和學號公開到 GitHub：【可以／不可以】
其他內容請不要改。完成後告訴我 PDF 的位置。
```

**修改海報的其他文字：**

```
請切換到 poster 分支，照 README.md 的「海報：給 AI 助理的填寫說明」修改海報，並重新匯出 PDF。

把：【海報上原本的文字】
改成：【新的文字】

其他內容請不要改。改完先讓我看 PDF，不要 push。
```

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

打開 http://127.0.0.1:5000 。登入後會先看到首頁，從你的餐廳和公用餐廳隨機推薦幾間（評分越高越容易出現）。按 `Ctrl+C` 停止伺服器。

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
8. 打開網址，註冊一個帳號並登入，確認可以使用。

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
- 網站是公開的，知道網址的人都能註冊。**不要在上面執行 `seed-demo`**，因為範例帳號的密碼寫在 [DEMO.md](DEMO.md) 裡。
- 網站有自己的資料庫 `instance/app.db`，一開始是空的，不會有你電腦上的帳號和餐廳。更新前可以到 **Files** 分頁下載一份備份。

## 切換語言（中文／英文）

登入後按頂端導覽列的「English」（手機在「☰ 選單」裡），登入和註冊頁則在右上角。再按「中文」就會切換回來。預設是中文，選擇會存在瀏覽器的 cookie 一年。使用者自己輸入的內容（例如餐廳名稱、評價）不會翻譯。

新增或修改介面文字時：

1. 用 `t()` 包住中文，例如模板寫 `{{ t('首頁') }}`，Python 寫 `t("已刪除好友 {name}", name=...)`，JavaScript 寫 `t('搜尋中…')`。
2. 在 `app/translations.py` 加上英文。JavaScript 用到的文字放在 `SCRIPT_ENGLISH`，其他放在 `ENGLISH`。

漏掉翻譯時，畫面會顯示中文，`tests/test_language.py` 也會失敗。

## 測試

```
.venv\Scripts\python -m unittest discover -s tests
```

## 資料庫與設定

- 第一次啟動時會自動建立 SQLite 資料庫 `instance/app.db`。`instance/` 資料夾不會上傳到 GitHub。
- 如果 pull 下來的程式改了資料表（例如新增欄位），請先刪除 `instance/app.db` 再啟動。舊的帳號和資料會消失。
- 可選的環境變數：
  - `DATABASE_URL`：改用其他資料庫，預設為 `sqlite:///app.db`。
  - `SECRET_KEY`：session 的加密金鑰。沒有設定時會自動產生，並存在 `instance/secret_key`。
