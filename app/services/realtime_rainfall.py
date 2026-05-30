from __future__ import annotations

from datetime import datetime
from math import inf
from typing import Any

import requests

from app.config import Settings


class RealtimeRainfallService:
    _TW_LOCATION_CENTERS: list[tuple[str, float, float]] = [
        ("基隆市", 25.1276, 121.7392),
        ("臺北市", 25.0375, 121.5637),
        ("新北市", 25.0169, 121.4628),
        ("桃園市", 24.9936, 121.3010),
        ("新竹市", 24.8039, 120.9647),
        ("新竹縣", 24.8387, 121.0177),
        ("苗栗縣", 24.5602, 120.8214),
        ("臺中市", 24.1477, 120.6736),
        ("彰化縣", 24.0518, 120.5161),
        ("南投縣", 23.9600, 120.9719),
        ("雲林縣", 23.7092, 120.5430),
        ("嘉義市", 23.4801, 120.4491),
        ("嘉義縣", 23.4518, 120.2555),
        ("臺南市", 22.9997, 120.2270),
        ("高雄市", 22.6273, 120.3014),
        ("屏東縣", 22.5519, 120.5488),
        ("宜蘭縣", 24.7021, 121.7378),
        ("花蓮縣", 23.9872, 121.6015),
        ("臺東縣", 22.7972, 121.1215),
        ("澎湖縣", 23.5712, 119.5793),
        ("金門縣", 24.4321, 118.3171),
        ("連江縣", 26.1605, 119.9517),
    ]

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def get_snapshot(self, lat: float, lng: float) -> dict[str, Any]:
        provider = self.settings.realtime_rainfall_provider.strip().lower()
        if not self.settings.realtime_rainfall_enabled:
            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": False,
                "status": "disabled",
                "note": "realtime rainfall is disabled",
            }

        if provider == "open_meteo":
            return self._fetch_open_meteo(lat, lng)
        if provider == "cwa_c0032_001":
            return self._fetch_cwa_c0032_001(lat, lng)

        return {
            "lat": lat,
            "lng": lng,
            "provider": provider,
            "enabled": True,
            "status": "failed",
            "note": f"unsupported provider: {provider}",
        }

    def _fetch_open_meteo(self, lat: float, lng: float) -> dict[str, Any]:
        provider = "open_meteo"
        try:
            response = requests.get(
                self.settings.open_meteo_base_url,
                params={
                    "latitude": lat,
                    "longitude": lng,
                    "current": "precipitation,rain,showers",
                    "timezone": self.settings.open_meteo_timezone,
                },
                timeout=self.settings.realtime_rainfall_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            current = payload.get("current", {}) if isinstance(payload, dict) else {}
            interval = int(current.get("interval", 3600) or 3600)
            precipitation_mm = float(current.get("precipitation", 0.0) or 0.0)
            rain_mm = float(current.get("rain", 0.0) or 0.0)
            showers_mm = float(current.get("showers", 0.0) or 0.0)

            # Convert the API interval sum into hourly intensity (mm/h).
            scale = 3600.0 / max(1, interval)
            rainfall_mm_per_hour = round(max(precipitation_mm, rain_mm, showers_mm) * scale, 3)
            rainfall_level = self._rainfall_level(rainfall_mm_per_hour)

            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": True,
                "status": "ok",
                "observed_at": current.get("time"),
                "interval_seconds": interval,
                "precipitation_mm": round(precipitation_mm, 3),
                "rain_mm": round(rain_mm, 3),
                "showers_mm": round(showers_mm, 3),
                "rainfall_mm_per_hour": rainfall_mm_per_hour,
                "rainfall_level": rainfall_level,
                "note": "fetched from Open-Meteo current weather",
            }
        except Exception as exc:
            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": True,
                "status": "failed",
                "note": f"realtime rainfall fetch failed: {exc}",
            }

    def _fetch_cwa_c0032_001(self, lat: float, lng: float) -> dict[str, Any]:
        provider = "cwa_c0032_001"
        auth = self.settings.cwa_authorization.strip()
        if not auth:
            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": True,
                "status": "failed",
                "note": "missing CWA_AUTHORIZATION",
            }

        location_name = self._nearest_tw_location_name(lat, lng)
        try:
            response = requests.get(
                self.settings.cwa_api_base_url,
                params={
                    "Authorization": auth,
                    "format": "JSON",
                    "locationName": location_name,
                    "elementName": "PoP",
                },
                timeout=self.settings.realtime_rainfall_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": True,
                "status": "failed",
                "note": f"CWA API request failed: {exc}",
            }

        try:
            records = payload.get("records", {})
            locations = records.get("location", [])
            if not locations:
                raise ValueError("records.location is empty")

            location = locations[0]
            elements = location.get("weatherElement", [])
            pop_element = next((item for item in elements if item.get("elementName") == "PoP"), None)
            if pop_element is None:
                raise ValueError("PoP element missing")
            times = pop_element.get("time", [])
            if not times:
                raise ValueError("PoP.time is empty")

            first_time = times[0]
            start_time = first_time.get("startTime")
            end_time = first_time.get("endTime")
            parameter = first_time.get("parameter", {})
            pop_text = str(parameter.get("parameterName", "0")).strip()
            pop_percent = float(pop_text) if pop_text else 0.0
            pop_percent = max(0.0, min(100.0, pop_percent))

            interval_seconds = self._interval_seconds(start_time, end_time)
            rainfall_mm_per_hour = self._pop_to_mm_per_hour(pop_percent)
            rainfall_level = self._rainfall_level(rainfall_mm_per_hour)

            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": True,
                "status": "ok",
                "observed_at": start_time,
                "interval_seconds": interval_seconds,
                "cwa_pop_percent": round(pop_percent, 1),
                "cwa_location_name": location.get("locationName", location_name),
                "rainfall_mm_per_hour": rainfall_mm_per_hour,
                "rainfall_level": rainfall_level,
                "note": f"CWA F-C0032-001 {location.get('locationName', location_name)} PoP={int(pop_percent)}%",
            }
        except Exception as exc:
            return {
                "lat": lat,
                "lng": lng,
                "provider": provider,
                "enabled": True,
                "status": "failed",
                "note": f"CWA payload parse failed: {exc}",
            }

    def level_multiplier(self, rainfall_level: str | None, rainfall_mm_per_hour: float | None) -> float:
        if rainfall_mm_per_hour is not None:
            if rainfall_mm_per_hour >= 30.0:
                return 1.25
            if rainfall_mm_per_hour >= 15.0:
                return 1.15
            if rainfall_mm_per_hour >= 5.0:
                return 1.08
            if rainfall_mm_per_hour >= 1.0:
                return 1.0
            return 0.93

        level = (rainfall_level or "moderate").strip().lower()
        if level == "heavy":
            return 1.12
        if level == "light":
            return 0.94
        return 1.0

    def _rainfall_level(self, mm_per_hour: float) -> str:
        if mm_per_hour >= 30.0:
            return "heavy"
        if mm_per_hour >= 5.0:
            return "moderate"
        return "light"

    def _nearest_tw_location_name(self, lat: float, lng: float) -> str:
        best_name = "花蓮縣"
        best_distance = inf
        for name, cy, cx in self._TW_LOCATION_CENTERS:
            dist = (lat - cy) ** 2 + (lng - cx) ** 2
            if dist < best_distance:
                best_distance = dist
                best_name = name
        return best_name

    def _interval_seconds(self, start_time: str | None, end_time: str | None) -> int | None:
        if not start_time or not end_time:
            return None
        try:
            start = datetime.fromisoformat(start_time)
            end = datetime.fromisoformat(end_time)
            seconds = int((end - start).total_seconds())
            return seconds if seconds > 0 else None
        except Exception:
            return None

    def _pop_to_mm_per_hour(self, pop_percent: float) -> float:
        # F-C0032-001 provides PoP (%) not direct rain amount; this converts
        # probability bands into a conservative rainfall intensity proxy.
        if pop_percent >= 80:
            return 20.0
        if pop_percent >= 60:
            return 12.0
        if pop_percent >= 40:
            return 6.0
        if pop_percent >= 20:
            return 2.0
        return 0.5
