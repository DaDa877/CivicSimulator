# CivicSimulator

以「馬太鞍溪事件情境」為核心的防災積木式模擬系統。

本專案聚焦競賽 MVP：
- 通報（Call）
- 分析（Analysis）
- 模組化（可拖拉積木）
- 標準化輸出（JSON / GeoJSON / CSV / API）

## 專案特色
- 主模擬器：輸入地址後一鍵完成通報、風險模擬、撤離路線建議。
- 功能模組工作台：拖拉模組後抓取即時資料並觸發模擬。
- 結果分析可視化：自動產出風險分布、趨勢圖、摘要指標。
- LINE 串接：在 LINE 輸入 `通報` 可完成地址回報與結果連結回傳。
- 情境資料：內建 `mataian_202509`（花蓮光復馬太鞍溪事件情境）。

## 目前版本可用頁面
- API 文件：`http://localhost:8000/docs`
- 主模擬器：`http://localhost:8000/simulator`
- 模組工作台：`http://localhost:8000/simulator/modular.html`
- 結果頁：`http://localhost:8000/simulator/results.html?simulation_id=<SIM_ID>`

## 快速開始（本機）

### 1. 安裝與啟動
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. 最小可運行模式（不用先申請金鑰）
- 保持 `.env` 預設值即可啟動。
- 系統會使用：
- Mock geocode（地址可正常跑流程）
- 無地圖模式（仍可完成模擬與輸出）

### 3. 完整模式（建議 Demo/評審使用）
- 設定 Google Maps API Key。
- 啟用即時雨量來源（Open-Meteo 或 CWA）。
- 若要 LINE 通報，設定 LINE 金鑰並使用 HTTPS Webhook。

## `.env` 主要設定
以下為最常用欄位：

```env
BASE_URL="http://localhost:8000"

LINE_CHANNEL_SECRET=""
LINE_CHANNEL_ACCESS_TOKEN=""

GOOGLE_MAPS_API_KEY=""
GOOGLE_MAPS_MAP_ID=""

REALTIME_RAINFALL_ENABLED=false
REALTIME_RAINFALL_PROVIDER="open_meteo"   # open_meteo / cwa_c0032_001
CWA_AUTHORIZATION=""

CWA_API_BASE_URL="https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-C0032-001"
CWA_TYPHOON_API_BASE_URL="https://opendata.cwa.gov.tw/api/v1/rest/datastore/W-C0034-005"
```

## API Key 設定指南

### Google Maps（地圖 + Geocode）
需啟用 API：
- `Maps JavaScript API`
- `Geocoding API`

建議先用 MVP 設定避免卡權限：
- Application restrictions: `None`
- API restrictions: 只勾上述兩個 API

填入 `.env`：
- `GOOGLE_MAPS_API_KEY`
- `GOOGLE_MAPS_MAP_ID`（選填）

### CWA（中央氣象署）
若要使用 CWA 資料：
- 申請 `Authorization` 後填入 `CWA_AUTHORIZATION`
- `REALTIME_RAINFALL_PROVIDER="cwa_c0032_001"`
- `REALTIME_RAINFALL_ENABLED=true`

### LINE Messaging API
填入 `.env`：
- `LINE_CHANNEL_SECRET`
- `LINE_CHANNEL_ACCESS_TOKEN`

LINE 後台設定：
- Webhook URL：`https://<你的公開網址>/v1/line/webhook`
- 啟用 `Use webhook`
- 建議關閉 LINE 預設自動回覆（避免衝突）

本機可用 ngrok：
```bash
ngrok http 8000
```

## 使用流程

### A. 主模擬器（`/simulator`）
1. 輸入地址。
2. 選擇降雨情境（light/moderate/heavy）。
3. 按「開始模擬」。
4. 取得風險圖層、撤離路線、Replay、CSV 連結。

說明：
- 目前 UI 已簡化，不顯示「事件階段 / 備註」欄位。
- 後端會使用預設 `event_phase=warning`、`note=simulator run`。

### B. 功能模組工作台（`/simulator/modular.html`）
1. 輸入地址。
2. 拖拉左側模組到「已選模組」。
3. 可先按「抓取即時資料」只看模組回傳。
4. 按「抓資料並啟動模擬」。
5. 查看：
- 模擬分析摘要
- 風險分布可視化
- 高風險格網時間趨勢

目前可拖拉模組：
- `recent_rainfall`
- `weather_forecast`
- `typhoon_info`
- `rain_trend_6h`
- `flood_risk_index`
- `landslide_risk_hint`
- `temperature_risk`
- `weather_alert_brief`

## LINE 測試流程
1. 啟動後端 + 啟動 ngrok（HTTPS）。
2. 將 ngrok URL 設為 LINE Webhook URL。
3. 在 LINE 對機器人輸入：`通報`
4. 再輸入地址（例：`花蓮縣光復鄉馬太鞍溪下游`）。
5. Bot 會回覆：
- 受理訊息
- simulation_id
- 可點擊的結果頁連結

## 主要 API（精簡）
- `POST /v1/reports`
- `POST /v1/simulations`
- `GET /v1/simulations/{simulation_id}`
- `GET /v1/simulations/{simulation_id}/hazard`
- `GET /v1/simulations/{simulation_id}/hazard.csv`
- `GET /v1/simulations/{simulation_id}/replay`
- `GET /v1/simulations/{simulation_id}/animation`
- `GET /v1/simulations/{simulation_id}/evacuation-route`
- `POST /v1/simulator/run`
- `POST /v1/simulator/modular-run`
- `GET /v1/realtime/rainfall`
- `GET /v1/realtime/weather`
- `GET /v1/realtime/typhoon`
- `GET /v1/realtime/modules`
- `POST /v1/line/webhook`

## 測試與規格輸出
```bash
pytest -q
python scripts/export_specs.py
```

## Docker 啟動
```bash
docker build -t civicsimulator .
docker run --rm -p 8000:8000 --env-file .env civicsimulator
```

## 安全與注意事項
- `.env` 不可上傳到 GitHub。
- 若 API key 或 token 外洩，請立即到平台重發。
- 模擬結果為決策輔助，不取代官方警報與強制疏散命令。

## 專案目錄
- `app/main.py`：API 與路由入口
- `app/services/simulation.py`：模擬核心
- `app/services/realtime_rainfall.py`：即時雨量來源
- `app/services/realtime_module.py`：模組化即時資料與衍生指標
- `data/scenarios/mataian_202509/`：事件情境資料
- `web/simulator/`：主模擬器、模組工作台、結果頁
- `tests/`：API 與流程測試

## Repository
- GitHub: https://github.com/DaDa877/CivicSimulator
