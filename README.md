# CivicSimulator

馬太鞍溪事件情境版防災模擬器（LINE 通報 + 風險模擬 + 撤離建議 + 地圖結果頁）。

## 專案現況
- LINE Bot 可接收「通報」並引導輸入地址
- 後端完成：通報、模擬、風險圖層、撤離路線、事件管理、資源媒合
- 模擬結果可在 `/simulator/results.html?simulation_id=...` 視覺化查看
- 即時資料可切換：`open_meteo` 或 `cwa_c0032_001`

## 1. 啟動方式
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

啟動後：
- API 文件：`http://localhost:8000/docs`
- 模擬器 UI：`http://localhost:8000/simulator`

## 2. 重要路由（目前版本）
- `POST /v1/reports`
- `POST /v1/simulations`
- `GET /v1/simulations/{simulation_id}`
- `GET /v1/simulations/{simulation_id}/hazard`
- `GET /v1/simulations/{simulation_id}/hazard.csv`
- `GET /v1/simulations/{simulation_id}/replay`
- `GET /v1/simulations/{simulation_id}/animation`
- `GET /v1/simulations/{simulation_id}/evacuation-route`
- `GET /v1/realtime/rainfall`
- `POST /v1/line/webhook`
- `POST /v1/simulator/run`
- `POST /v1/incidents`
- `POST /v1/resource-requests`

## 3. 環境變數設定
先複製檔案：
```bash
copy .env.example .env
```

請在 `.env` 填入：
- `BASE_URL`
- `LINE_CHANNEL_SECRET`
- `LINE_CHANNEL_ACCESS_TOKEN`
- `GOOGLE_MAPS_API_KEY`
- `GOOGLE_MAPS_MAP_ID`（可空）
- `REALTIME_RAINFALL_ENABLED`
- `REALTIME_RAINFALL_PROVIDER`
- `CWA_AUTHORIZATION`（當使用 CWA 時）

## 4. API Key 詳細設定

### 4.1 LINE Messaging API（Webhook）
1. 到 LINE Developers 建立 Provider。
2. 建立 Messaging API Channel。
3. 在 Channel Basic settings / Messaging API 取得：
- `Channel secret` -> `LINE_CHANNEL_SECRET`
- `Channel access token (long-lived)` -> `LINE_CHANNEL_ACCESS_TOKEN`
4. 設定 Webhook URL：
- `https://你的公開網址/v1/line/webhook`
5. 在 LINE 後台開啟：
- `Use webhook` = Enabled
- 建議關閉預設自動回覆（避免和你後端回覆衝突）。

本機開發通常用 ngrok：
```bash
ngrok http 8000
```
把 ngrok 的 `https://...` 網址填到 `BASE_URL` 與 LINE Webhook URL。

### 4.2 Google Maps API Key
1. 到 Google Cloud Console 建立專案。
2. 啟用 Billing（地圖服務需要）。
3. 啟用 API：
- `Maps JavaScript API`
- `Geocoding API`
4. 建立 API Key，填到：
- `GOOGLE_MAPS_API_KEY`

#### Map ID（選填）
若你要套用雲端地圖樣式：
1. 在 Google Cloud 建立 Map ID
2. 填到 `GOOGLE_MAPS_MAP_ID`

#### 限制設定（很重要）
目前程式使用同一把 Key 同時給：
- 前端地圖（瀏覽器）
- 後端 Geocoding（伺服器）

所以若你把 Key 設成「僅 HTTP referrer」可能導致後端 Geocoding 被拒絕；
若設成「僅 IP」又可能導致前端地圖失敗。

MVP 建議：
- Application restrictions: `None`（先求能跑）
- API restrictions: 只勾 `Maps JavaScript API`、`Geocoding API`
- 設好配額告警

正式環境建議改版成兩把 key（前端/後端分離）。

### 4.3 CWA 開放資料 API（F-C0032-001）
1. 到中央氣象署開放資料平台註冊帳號。
2. 申請並取得授權碼（Authorization）。
3. `.env` 設定：
```env
REALTIME_RAINFALL_ENABLED=true
REALTIME_RAINFALL_PROVIDER="cwa_c0032_001"
CWA_AUTHORIZATION="你的授權碼"
```

程式會使用 `F-C0032-001` 的 `PoP`（降雨機率）轉換成模擬用雨量強度。

## 5. 即時雨量來源切換

### Open-Meteo
```env
REALTIME_RAINFALL_ENABLED=true
REALTIME_RAINFALL_PROVIDER="open_meteo"
```

### CWA
```env
REALTIME_RAINFALL_ENABLED=true
REALTIME_RAINFALL_PROVIDER="cwa_c0032_001"
CWA_AUTHORIZATION="你的授權碼"
```

測試：
```bash
curl "http://localhost:8000/v1/realtime/rainfall?lat=23.6692&lng=121.4235"
```

## 6. LINE 測試流程
1. 啟動後端與 ngrok。
2. LINE Webhook Verify 成功後，加入 Bot 好友。
3. 傳送 `通報`。
4. 再傳地址（例：`花蓮縣光復鄉馬太鞍溪下游`）。
5. Bot 回覆「地圖版結果連結」，點開可看到：
- 風險圖層
- 撤離路線
- 動畫與 JSON/CSV 連結

## 7. 測試指令
```bash
pytest -q
python scripts/export_specs.py
```

## 8. 安全注意事項
- `.env` 不可上傳 GitHub（本專案已在 `.gitignore` 排除）。
- 若金鑰曾外洩，請立即到平台「重發新 key / token」。
- 建議設定 API 配額上限與告警，避免被盜刷。

## 9. 目錄重點
- `app/main.py`：API 與 LINE webhook 入口
- `app/services/simulation.py`：風險模擬核心
- `app/services/realtime_rainfall.py`：即時雨量來源整合
- `data/scenarios/mataian_202509/`：情境參數與資料集
- `web/simulator/`：前端頁面（含結果頁）
