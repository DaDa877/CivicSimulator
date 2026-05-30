# 馬太鞍溪災害完整模擬器（Google 地圖版）

此專案提供可直接操作的完整流程：
- Web 介面：`/simulator`
- API 文件：`/docs`
- 一鍵流程：通報 -> 風險模擬 -> 動畫重播 -> 撤離路徑 -> 事件建立 -> 資源媒合
- 地圖底圖：Google Maps JavaScript API

## 1. 核心端點
- 情境資料：
  - `GET /v1/scenarios`
  - `GET /v1/scenarios/current`
- 模擬流程：
  - `POST /v1/simulator/run`
  - `GET /v1/simulations/{id}/hazard`
  - `GET /v1/simulations/{id}/replay`
  - `GET /v1/simulations/{id}/hazard.csv`
  - `GET /v1/simulations/{id}/evacuation-route`
- 事件與資源：
  - `POST /v1/incidents`
  - `POST /v1/resource-requests`
  - `GET /v1/incidents/{id}/resource-matches`
  - `GET /v1/incidents.csv`

## 2. 啟動
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

啟動後：
- `http://localhost:8000/simulator`
- `http://localhost:8000/docs`

## 3. Google 地圖設定（必要）
1. 複製 `.env.example` 成 `.env`
2. 設定以下環境變數：
   - `GOOGLE_MAPS_API_KEY=你的API金鑰`
   - `GOOGLE_MAPS_MAP_ID=你的MapID`（可留空）
   - `LINE_CHANNEL_SECRET=你的LINE Channel Secret`
   - `LINE_CHANNEL_ACCESS_TOKEN=你的LINE Channel Access Token`
3. 重新啟動伺服器

若未設定 `GOOGLE_MAPS_API_KEY`，`/simulator` 會提示未啟用地圖。

### 地形圖與視角
在 `/simulator` 工具列可直接切換：
- `Roadmap`
- `Terrain`（地形圖）
- `Satellite`
- `Tilt 45°`（近 3D 視角，依地區與縮放層級支援）

## 4. 一鍵示範（CLI）
```bash
python scripts/client_sample.py
```

會呼叫 `/v1/simulator/run` 並輸出：
- `report_id`
- `simulation_id`
- `incident_id`
- 媒合資源結果
- replay 與 csv 摘要

## 5. 情境資料來源
- `data/scenarios/mataian_202509/scenario.json`
- `data/scenarios/mataian_202509/resources.json`
- `data/scenarios/mataian_202509/observations.json`

## 6. 測試與規格輸出
```bash
pytest -q
python scripts/export_specs.py
```

## 7. 注意事項
- 系統輸出是決策輔助，不替代官方警報。
- GIF 為輕量 artifact；完整時間步重播請用 `/replay` 與 `/simulator`。
