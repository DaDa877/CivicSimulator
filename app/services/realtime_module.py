from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests

from app.config import Settings
from app.services.realtime_rainfall import RealtimeRainfallService


class RealtimeModuleService:
    def __init__(self, settings: Settings, rainfall_service: RealtimeRainfallService) -> None:
        self.settings = settings
        self.rainfall_service = rainfall_service

    def get_recent_rainfall(self, lat: float, lng: float) -> dict[str, Any]:
        return self.rainfall_service.get_snapshot(lat, lng)

    def get_weather_forecast(self, lat: float, lng: float, days: int = 3) -> dict[str, Any]:
        try:
            response = requests.get(
                self.settings.open_meteo_base_url,
                params={
                    "latitude": lat,
                    "longitude": lng,
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "hourly": "temperature_2m,precipitation_probability,precipitation",
                    "timezone": self.settings.open_meteo_timezone,
                    "forecast_days": max(1, min(7, int(days))),
                },
                timeout=self.settings.realtime_rainfall_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            return {
                "lat": lat,
                "lng": lng,
                "provider": "open_meteo_forecast",
                "status": "failed",
                "timezone": self.settings.open_meteo_timezone,
                "daily": [],
                "hourly_preview": [],
                "note": f"weather forecast fetch failed: {exc}",
            }

        daily_data = payload.get("daily", {}) if isinstance(payload, dict) else {}
        times = daily_data.get("time", []) if isinstance(daily_data, dict) else []
        temp_max = daily_data.get("temperature_2m_max", []) if isinstance(daily_data, dict) else []
        temp_min = daily_data.get("temperature_2m_min", []) if isinstance(daily_data, dict) else []
        precip_prob_max = daily_data.get("precipitation_probability_max", []) if isinstance(daily_data, dict) else []
        weather_code = daily_data.get("weather_code", []) if isinstance(daily_data, dict) else []

        daily: list[dict[str, Any]] = []
        for idx, day in enumerate(times):
            daily.append(
                {
                    "date": day,
                    "temp_max_c": self._safe_at(temp_max, idx),
                    "temp_min_c": self._safe_at(temp_min, idx),
                    "precip_probability_max": self._safe_at(precip_prob_max, idx),
                    "weather_code": self._safe_at(weather_code, idx),
                }
            )

        hourly_data = payload.get("hourly", {}) if isinstance(payload, dict) else {}
        h_time = hourly_data.get("time", []) if isinstance(hourly_data, dict) else []
        h_temp = hourly_data.get("temperature_2m", []) if isinstance(hourly_data, dict) else []
        h_precip = hourly_data.get("precipitation", []) if isinstance(hourly_data, dict) else []
        h_prob = hourly_data.get("precipitation_probability", []) if isinstance(hourly_data, dict) else []

        hourly_preview: list[dict[str, Any]] = []
        for idx in range(min(12, len(h_time))):
            hourly_preview.append(
                {
                    "time": h_time[idx],
                    "temperature_c": self._safe_at(h_temp, idx),
                    "precipitation_mm": self._safe_at(h_precip, idx),
                    "precipitation_probability": self._safe_at(h_prob, idx),
                }
            )

        return {
            "lat": lat,
            "lng": lng,
            "provider": "open_meteo_forecast",
            "status": "ok",
            "timezone": payload.get("timezone", self.settings.open_meteo_timezone),
            "daily": daily,
            "hourly_preview": hourly_preview,
            "note": "fetched from Open-Meteo forecast API",
        }

    def get_typhoon_info(self) -> dict[str, Any]:
        provider = "cwa_w_c0034_005"
        auth = self.settings.cwa_authorization.strip()
        if not auth:
            return {
                "provider": provider,
                "status": "unavailable",
                "as_of": None,
                "active_count": 0,
                "items": [],
                "note": "missing CWA_AUTHORIZATION",
            }

        try:
            response = requests.get(
                self.settings.cwa_typhoon_api_base_url,
                params={"Authorization": auth, "format": "JSON"},
                timeout=self.settings.realtime_rainfall_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            return {
                "provider": provider,
                "status": "failed",
                "as_of": None,
                "active_count": 0,
                "items": [],
                "note": f"typhoon fetch failed: {exc}",
            }

        items = self._extract_typhoon_items(payload)
        as_of = self._extract_as_of(payload)
        status = "ok" if items else "ok"
        note = "active typhoon messages from CWA" if items else "no active typhoon item detected in payload"

        return {
            "provider": provider,
            "status": status,
            "as_of": as_of,
            "active_count": len(items),
            "items": items,
            "note": note,
        }

    def get_rain_trend_6h(
        self,
        lat: float,
        lng: float,
        forecast: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        weather = forecast or self.get_weather_forecast(lat, lng)
        hourly = weather.get("hourly_preview", []) if isinstance(weather, dict) else []
        trend: list[dict[str, Any]] = []
        total_mm = 0.0
        max_prob = 0.0
        for item in hourly[:6]:
            mm = self._to_float(item.get("precipitation_mm"))
            prob = self._to_float(item.get("precipitation_probability"))
            total_mm += mm
            max_prob = max(max_prob, prob)
            trend.append(
                {
                    "time": item.get("time"),
                    "precipitation_mm": mm,
                    "precipitation_probability": prob,
                    "rainfall_level": self._rainfall_level_by_mm(mm),
                }
            )
        return {
            "provider": "derived_open_meteo_forecast",
            "status": "ok" if weather.get("status") == "ok" else weather.get("status", "unknown"),
            "window_hours": 6,
            "total_precipitation_mm": round(total_mm, 2),
            "max_precipitation_probability": round(max_prob, 1),
            "trend": trend,
            "note": "derived from Open-Meteo hourly forecast",
        }

    def get_flood_risk_index(
        self,
        lat: float,
        lng: float,
        rainfall: dict[str, Any] | None = None,
        forecast: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rain = rainfall or self.get_recent_rainfall(lat, lng)
        weather = forecast or self.get_weather_forecast(lat, lng)

        current_mm = self._to_float(rain.get("rainfall_mm_per_hour"))
        rain_level = str(rain.get("rainfall_level") or "").lower()
        level_points = {"light": 20.0, "moderate": 45.0, "heavy": 70.0}.get(rain_level, 10.0)
        current_points = min(current_mm * 8.0, 50.0)

        pop = 0.0
        daily = weather.get("daily", []) if isinstance(weather, dict) else []
        if daily:
            pop = self._to_float(daily[0].get("precip_probability_max"))
        forecast_points = min(pop * 0.4, 35.0)

        score = min(100.0, round(level_points + current_points + forecast_points, 1))
        if score >= 75:
            level = "high"
        elif score >= 45:
            level = "medium"
        else:
            level = "low"

        return {
            "provider": "derived_hybrid",
            "status": "ok",
            "risk_score": score,
            "risk_level": level,
            "signals": {
                "current_rainfall_mm_per_hour": current_mm,
                "current_rainfall_level": rain_level or None,
                "forecast_precip_probability_max": pop,
            },
            "note": "heuristic flood risk index for decision support only",
        }

    def get_landslide_risk_hint(
        self,
        lat: float,
        lng: float,
        rainfall: dict[str, Any] | None = None,
        flood_risk: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rain = rainfall or self.get_recent_rainfall(lat, lng)
        flood = flood_risk or self.get_flood_risk_index(lat, lng, rainfall=rain)
        mm = self._to_float(rain.get("rainfall_mm_per_hour"))
        flood_score = self._to_float(flood.get("risk_score"))
        score = min(100.0, round(mm * 6.0 + flood_score * 0.55 + 15.0, 1))
        if score >= 80:
            level = "high"
            advice = "避免接近溪谷與邊坡道路，優先向高處或避難點移動。"
        elif score >= 50:
            level = "medium"
            advice = "持續注意落石與泥流徵兆，預先規劃撤離路線。"
        else:
            level = "low"
            advice = "目前風險較低，仍建議關注後續降雨變化。"
        return {
            "provider": "derived_hybrid",
            "status": "ok",
            "risk_score": score,
            "risk_level": level,
            "advice": advice,
            "note": "rapid landslide hint based on rainfall signals; not an official warning",
        }

    def get_temperature_risk(
        self,
        lat: float,
        lng: float,
        forecast: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        weather = forecast or self.get_weather_forecast(lat, lng)
        daily = weather.get("daily", []) if isinstance(weather, dict) else []
        if not daily:
            return {
                "provider": "derived_open_meteo_forecast",
                "status": "failed",
                "risk_level": "unknown",
                "note": "missing daily forecast data",
            }

        today = daily[0]
        t_max = self._to_float(today.get("temp_max_c"))
        t_min = self._to_float(today.get("temp_min_c"))
        if t_max >= 36.0:
            level = "high"
            advice = "高溫風險高，戶外作業請補水並縮短曝曬時間。"
        elif t_max >= 33.0:
            level = "medium"
            advice = "高溫風險中等，請留意中暑與體力消耗。"
        else:
            level = "low"
            advice = "高溫風險較低。"
        return {
            "provider": "derived_open_meteo_forecast",
            "status": "ok",
            "date": today.get("date"),
            "temp_max_c": t_max,
            "temp_min_c": t_min,
            "risk_level": level,
            "advice": advice,
            "note": "derived from daily max/min temperature",
        }

    def get_weather_alert_brief(
        self,
        lat: float,
        lng: float,
        forecast: dict[str, Any] | None = None,
        typhoon: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        weather = forecast or self.get_weather_forecast(lat, lng)
        storm = typhoon or self.get_typhoon_info()
        alerts: list[str] = []

        if self._to_float(storm.get("active_count")) > 0:
            alerts.append("目前有颱風活動，請留意官方警報更新。")

        daily = weather.get("daily", []) if isinstance(weather, dict) else []
        if daily:
            pop = self._to_float(daily[0].get("precip_probability_max"))
            if pop >= 70:
                alerts.append("今日降雨機率偏高，建議提早完成防災整備。")
            t_max = self._to_float(daily[0].get("temp_max_c"))
            if t_max >= 35:
                alerts.append("今日高溫偏高，外勤與撤離行動請注意補水降溫。")

        if not alerts:
            alerts.append("目前未偵測到明顯天氣警示訊號。")

        return {
            "provider": "derived_hybrid",
            "status": "ok",
            "alerts": alerts,
            "alert_count": len(alerts),
            "note": "summary from typhoon and forecast modules",
        }

    def get_modules(self, modules: list[str], lat: float, lng: float) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen = []
        cache: dict[str, dict[str, Any]] = {}

        def _rain() -> dict[str, Any]:
            if "recent_rainfall" not in cache:
                cache["recent_rainfall"] = self.get_recent_rainfall(lat, lng)
            return cache["recent_rainfall"]

        def _weather() -> dict[str, Any]:
            if "weather_forecast" not in cache:
                cache["weather_forecast"] = self.get_weather_forecast(lat, lng)
            return cache["weather_forecast"]

        def _typhoon() -> dict[str, Any]:
            if "typhoon_info" not in cache:
                cache["typhoon_info"] = self.get_typhoon_info()
            return cache["typhoon_info"]

        def _flood() -> dict[str, Any]:
            if "flood_risk_index" not in cache:
                cache["flood_risk_index"] = self.get_flood_risk_index(lat, lng, rainfall=_rain(), forecast=_weather())
            return cache["flood_risk_index"]

        for name in modules:
            key = str(name).strip().lower()
            if not key or key in seen:
                continue
            seen.append(key)
            if key == "recent_rainfall":
                out.append({"name": key, "result": _rain()})
            elif key == "weather_forecast":
                out.append({"name": key, "result": _weather()})
            elif key == "typhoon_info":
                out.append({"name": key, "result": _typhoon()})
            elif key == "rain_trend_6h":
                out.append({"name": key, "result": self.get_rain_trend_6h(lat, lng, forecast=_weather())})
            elif key == "flood_risk_index":
                out.append({"name": key, "result": _flood()})
            elif key == "landslide_risk_hint":
                out.append(
                    {
                        "name": key,
                        "result": self.get_landslide_risk_hint(lat, lng, rainfall=_rain(), flood_risk=_flood()),
                    }
                )
            elif key == "temperature_risk":
                out.append({"name": key, "result": self.get_temperature_risk(lat, lng, forecast=_weather())})
            elif key == "weather_alert_brief":
                out.append(
                    {
                        "name": key,
                        "result": self.get_weather_alert_brief(lat, lng, forecast=_weather(), typhoon=_typhoon()),
                    }
                )
            else:
                out.append({"name": key, "result": {"status": "unsupported", "note": f"unsupported module: {key}"}})
        return out

    def infer_rainfall_level(self, module_results: list[dict[str, Any]], fallback: str = "moderate") -> str:
        for item in module_results:
            if item.get("name") != "recent_rainfall":
                continue
            rainfall = item.get("result", {})
            level = str(rainfall.get("rainfall_level", "")).strip().lower()
            if level in {"light", "moderate", "heavy"}:
                return level

        for item in module_results:
            if item.get("name") != "weather_forecast":
                continue
            daily = item.get("result", {}).get("daily", [])
            if not daily:
                continue
            first = daily[0]
            pop = first.get("precip_probability_max")
            try:
                val = float(pop)
            except Exception:
                continue
            if val >= 70:
                return "heavy"
            if val >= 35:
                return "moderate"
            return "light"

        return fallback

    def _extract_typhoon_items(self, payload: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        stack = [payload]
        visited = set()
        while stack:
            node = stack.pop()
            node_id = id(node)
            if node_id in visited:
                continue
            visited.add(node_id)

            if isinstance(node, dict):
                keys_lower = {k.lower() for k in node.keys()}
                has_typhoon_hint = any(
                    hint in keys_lower
                    for hint in ("typhoonname", "cwatyphoonno", "typhoonno", "tropicalcyclonename", "name")
                )
                if has_typhoon_hint:
                    name = (
                        node.get("typhoonName")
                        or node.get("typhoonname")
                        or node.get("tropicalCycloneName")
                        or node.get("name")
                    )
                    number = node.get("cwaTyphoonNo") or node.get("typhoonNo") or node.get("no")
                    status = node.get("status") or node.get("warnStatus") or node.get("alert")
                    lat = node.get("lat") or node.get("latitude")
                    lng = node.get("lon") or node.get("lng") or node.get("longitude")
                    if name or number or status:
                        items.append(
                            {
                                "name": name,
                                "number": number,
                                "status": status,
                                "lat": lat,
                                "lng": lng,
                            }
                        )
                for value in node.values():
                    if isinstance(value, (dict, list)):
                        stack.append(value)
            elif isinstance(node, list):
                for value in node:
                    if isinstance(value, (dict, list)):
                        stack.append(value)

        unique: list[dict[str, Any]] = []
        seen = set()
        for item in items:
            key = (str(item.get("number")), str(item.get("name")), str(item.get("status")))
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique[:12]

    def _extract_as_of(self, payload: Any) -> str | None:
        if not isinstance(payload, dict):
            return datetime.now(timezone.utc).isoformat()
        records = payload.get("records", {})
        if isinstance(records, dict):
            for key in ("datasetDescription", "dataid", "content"):
                if key in records and isinstance(records[key], str):
                    return records[key]
        return datetime.now(timezone.utc).isoformat()

    def _safe_at(self, arr: list[Any], idx: int) -> Any:
        if not isinstance(arr, list) or idx < 0 or idx >= len(arr):
            return None
        return arr[idx]

    def _to_float(self, value: Any, default: float = 0.0) -> float:
        try:
            if value is None:
                return default
            return float(value)
        except Exception:
            return default

    def _rainfall_level_by_mm(self, mm_per_hour: float) -> str:
        if mm_per_hour >= 15:
            return "heavy"
        if mm_per_hour >= 5:
            return "moderate"
        return "light"
