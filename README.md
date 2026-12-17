# 訓練紀錄（Training Record）

個人健身紀錄 PWA，可加入 iPhone 主畫面當 App 使用。後端是 FastAPI + SQLModel + SQLite，前端是原生 HTML/CSS/JS，沒有建置步驟。單人使用，以一組密碼登入。

## 功能

- **訓練**：從空白、範本或「今天輪到」的部位開始，按一下就帶入上次的動作和數字。逐組記錄重量與次數，點「上次」帶入上次數字，完成一組後自動開始休息計時。開始訓練時會提醒開啟 Apple Watch 的體能訓練。
- **加重提示**：上次每組都做到相同次數時，提示下次可以加一級重量。
- **紀錄**：月曆／清單瀏覽、補登、編輯、刪除、再做一次、存成範本。
- **動作**：依肌群分類、搜尋，查看歷史、PR 和趨勢，也能新增、修改、合併動作。
- **分析**：每週次數／容量／時長、肌群占比、逐週肌群目標、動作估計 1RM、體重與容量雙軸圖，可切換月／季／年／全部。
- **PR**：最大重量、估計 1RM（Epley：重量 × (1 + 次數 ÷ 30)，只算 1～12 下）、單組最大容量。
- **輔助動作**（例如輔助引體向上）：輸入輔助重量，有效負重 = 當時體重 − 輔助重量。輔助越少越強。
- **鎖定畫面休息提醒**：iOS 16.4 以上，從主畫面開啟後可在設定中允許通知。
- **匯入／匯出**：可匯入 FitFit 的 CSV，可匯出 CSV 與整份 SQLite 備份。每天自動備份一次，保留 30 天。

時區預設為 Asia/Taipei，一週從週一開始。

## 安裝（Docker）

```sh
git clone https://github.com/peter94135/training-record-public.git
cd training-record-public
cp .env.example .env
# 編輯 .env，填入 APP_PASSWORD（夠長的密碼）；APP_SECRET 可留空，會自動產生
chmod 600 .env
docker compose up -d --build
curl http://127.0.0.1:8083/healthz
```

開啟 <http://127.0.0.1:8083>，用 `.env` 的密碼登入。密碼空白會拒絕登入。改了 `.env` 後執行 `docker compose up -d --force-recreate`，改密碼會讓舊的登入失效。

資料存在 Docker volume `training-record_training_data`，每日備份放在 `./data/daily-backups/`。服務只綁定本機 `127.0.0.1`，不會直接暴露到區域網路。

## 在手機上使用

PWA 和通知需要 HTTPS。一種簡單的做法是用 [Tailscale Funnel](https://tailscale.com/kb/1223/funnel)：

```sh
tailscale funnel --bg --https=443 http://127.0.0.1:8083
tailscale funnel status
```

用輸出的 HTTPS 網址在 iPhone Safari 開啟，登入後「分享 → 加入主畫面」。Funnel 會讓服務對整個網際網路公開，只靠 `APP_PASSWORD` 保護，請用夠長的密碼。關閉：`tailscale funnel --https=443 off`。

PWA 只快取介面，不快取資料，也沒有離線寫入佇列。離線時存檔會顯示失敗，恢復連線後點重試。

## 同步體重（選用）

輔助動作的有效負重需要體重，可以在「設定 → 體重」手動輸入，也可以從 Apple 健康的匯出檔同步：

1. 把 Apple 健康匯出的 CSV 依下列結構放在專案的 `health/` 資料夾（每次匯出一個子資料夾，名稱依日期排序，較新的覆蓋較舊的同一天）：
   ```
   health/<匯出日期>/04_身體組成/HKQuantityTypeIdentifierBodyMass_*.csv
   ```
   CSV 需要 `startDate`（格式 `2026-01-31 08:00:00 +0800`）、`value`、`unit`（kg 或 lb）欄位。
2. 取消 `docker-compose.yml` 中 `HEALTH_DIR` 與 `./health:/healthall:ro` 兩行的註解，重新 `docker compose up -d`。
3. 到「設定 → 同步健康資料」，先預覽要新增和取代的體重，按「同步」才寫入。每天取最早一筆；同一天已有的紀錄會被取代；寫入前會自動備份。

介面上這個功能寫作「HealthAll」，是作者整理健康匯出用的工具名稱，只要資料夾結構相同即可使用。

## 備份與還原

- 服務運行時每五分鐘檢查一次，每天建立一份 `data/daily-backups/training-YYYY-MM-DD.db`，保留最近 30 天。使用 SQLite backup API，並做完整性與外鍵檢查。
- 「設定 → 整庫備份」可下載目前的完整 SQLite。
- CSV 為 FitFit 的 13 欄格式，無法保存範本、組類型、RPE、訓練備註與設定，完整保留請用 SQLite 備份。

還原到新的 volume（把檔名與 volume 名稱換成實際值；`/original` 掛載原 volume 以沿用簽章金鑰）：

```sh
docker compose stop training
export TRAINING_VOLUME=training-record_restored
docker compose run --rm --no-deps -v training-record_training_data:/original:ro training python -m scripts.migrate_storage /original /app/data --database /app/backups/training-YYYY-MM-DD.db
docker compose up -d training
```

確認還原成功後，把同一個 `TRAINING_VOLUME` 寫進 `.env`，之後的 Compose 指令才會使用這個 volume。

容器運行時不要從主機直接寫入 volume 裡的資料庫，所有修改請透過網頁或 HTTP API。

## 開發

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/playwright install chromium  # 已有 macOS Google Chrome 可略過
.venv/bin/python -m pytest -q
DATA_DIR=/tmp/training-dev .venv/bin/uvicorn app.main:app --port 8792 --reload
```

測試每次使用獨立的暫存資料庫，不讀 `.env`，包含 API、資料完整性、PR／容量公式、前端版本號與手機尺寸的 Playwright 介面測試。API 文件在本機 `/docs`，除了登入和健康檢查外都需要 Bearer JWT。

修改 `web/` 時，請同時更新 `index.html`、`manifest.webmanifest`、`sw.js` 裡的 `?v=` 版本號與 `CACHE` 名稱，手機才會拿到新版。

匯入 FitFit CSV 到開發用資料庫：

```sh
.venv/bin/python scripts/import_fitfit.py --db /tmp/training-dev/training.db 'workout records.csv'
```

## 授權

[MIT](LICENSE)
