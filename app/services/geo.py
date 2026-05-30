from __future__ import annotations

import hashlib
from typing import Any

import requests

from app.config import Settings
from app.models import GeocodeConfidence, ReportNormalized


class GeocodeService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def geocode(self, address: str) -> ReportNormalized:
        if self.settings.google_maps_api_key:
            result = self._google_geocode(address)
            if result is not None:
                return result
        return self._mock_geocode(address)

    def _google_geocode(self, address: str) -> ReportNormalized | None:
        endpoint = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {
            "address": address,
            "key": self.settings.google_maps_api_key,
            "region": self.settings.geocode_region,
            "language": self.settings.geocode_language,
        }
        try:
            response = requests.get(endpoint, params=params, timeout=8)
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None

        if payload.get("status") != "OK":
            return None

        first = payload.get("results", [{}])[0]
        geometry: dict[str, Any] = first.get("geometry", {})
        location = geometry.get("location", {})
        lat = location.get("lat")
        lng = location.get("lng")
        if lat is None or lng is None:
            return None

        location_type = geometry.get("location_type", "")
        if location_type == "ROOFTOP":
            confidence = GeocodeConfidence.high
        elif location_type in {"RANGE_INTERPOLATED", "GEOMETRIC_CENTER"}:
            confidence = GeocodeConfidence.medium
        else:
            confidence = GeocodeConfidence.low

        admin_area = ""
        for component in first.get("address_components", []):
            types = set(component.get("types", []))
            if "administrative_area_level_1" in types:
                admin_area = component.get("long_name", "")
                break

        return ReportNormalized(
            lat=float(lat),
            lng=float(lng),
            geocode_confidence=confidence,
            admin_area=admin_area,
            source="google",
        )

    def _mock_geocode(self, address: str) -> ReportNormalized:
        digest = hashlib.sha256(address.encode("utf-8")).hexdigest()
        seed = int(digest[:16], 16)

        # Taiwan-ish lat/lng bounds for deterministic offline demo.
        lat = 21.9 + (seed % 14000) / 10000.0
        lng = 120.0 + ((seed // 14000) % 20000) / 10000.0
        admin = "Hualien County" if lat > 23.2 else "Taiwan"

        return ReportNormalized(
            lat=round(min(max(lat, -90), 90), 6),
            lng=round(min(max(lng, -180), 180), 6),
            geocode_confidence=GeocodeConfidence.medium,
            admin_area=admin,
            source="mock",
        )

