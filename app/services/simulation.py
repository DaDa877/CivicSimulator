from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.models import ReportRecord, SimulationStatus
from app.services.realtime_rainfall import RealtimeRainfallService
from app.services.scenario import ScenarioService
from app.store import InMemoryStore


@dataclass
class SourceSeed:
    lat: float
    lng: float
    weight: float


def risk_to_level(score: float) -> str:
    if score >= 0.75:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


class SimulationService:
    def __init__(
        self,
        settings: Settings,
        store: InMemoryStore,
        scenario_service: ScenarioService,
        rainfall_service: RealtimeRainfallService,
    ) -> None:
        self.settings = settings
        self.store = store
        self.scenario_service = scenario_service
        self.rainfall_service = rainfall_service
        self._jobs: dict[str, threading.Thread] = {}

    def start_job(
        self,
        simulation_id: str,
        report: ReportRecord,
        scenario_id: str,
        event_phase: str,
        rainfall_level: str = "moderate",
    ) -> None:
        worker = threading.Thread(
            target=self._run_job,
            args=(simulation_id, report, scenario_id, event_phase, rainfall_level),
            daemon=True,
        )
        self._jobs[simulation_id] = worker
        worker.start()

    def _run_job(
        self,
        simulation_id: str,
        report: ReportRecord,
        scenario_id: str,
        event_phase: str,
        rainfall_level: str,
    ) -> None:
        self.store.update_simulation(simulation_id, status=SimulationStatus.running, message="simulation running")
        try:
            time.sleep(0.3)
            hazard = self.generate_hazard(
                report,
                scenario_id=scenario_id,
                event_phase=event_phase,
                rainfall_level=rainfall_level,
            )
            self.store.update_simulation(simulation_id, message="hazard generated")
            time.sleep(0.3)
            self.store.update_simulation(
                simulation_id,
                status=SimulationStatus.done,
                message="simulation complete",
                artifacts={"hazard_geojson": hazard},
            )
        except Exception as exc:
            self.store.update_simulation(
                simulation_id,
                status=SimulationStatus.failed,
                message=f"simulation failed: {exc}",
            )

    def generate_hazard(
        self,
        report: ReportRecord,
        *,
        scenario_id: str,
        event_phase: str,
        rainfall_level: str,
    ) -> dict[str, Any]:
        scenario = self.scenario_service.load_scenario(scenario_id)
        profile = scenario.get("simulation_profile", {})
        center_lat = report.normalized.lat
        center_lng = report.normalized.lng

        radius = int(profile.get("grid_radius", self.settings.grid_radius))
        spacing = float(profile.get("grid_spacing_degrees", self.settings.grid_spacing_degrees))
        steps = int(profile.get("steps", self.settings.simulation_steps))
        step_minutes = int(profile.get("step_minutes", self.settings.simulation_step_minutes))
        weights = profile.get("weights", {})
        phase_factor = float(profile.get("phase_factor", {}).get(event_phase, 1.0))

        realism = profile.get("realism", {}) if isinstance(profile, dict) else {}
        source_decay_m = float(realism.get("source_decay_meters", 850.0))
        diffusion_factor = float(realism.get("diffusion_factor", 0.38))
        advection_factor = float(realism.get("advection_factor", 0.44))
        memory_factor = float(realism.get("memory_factor", 0.28))

        rainfall_snapshot = self.rainfall_service.get_snapshot(center_lat, center_lng)
        rainfall_mm_per_hour = rainfall_snapshot.get("rainfall_mm_per_hour")
        rainfall_multiplier = self.rainfall_service.level_multiplier(rainfall_level, rainfall_mm_per_hour)

        source_seeds = self._build_source_seeds(center_lat, center_lng, scenario_id)

        # Precompute static susceptibility factors for each grid cell.
        cell_static: dict[tuple[int, int], dict[str, Any]] = {}
        for i in range(-radius, radius + 1):
            for j in range(-radius, radius + 1):
                lat = center_lat + i * spacing
                lng = center_lng + j * spacing

                slope_factor = self._slope_factor(lat, lng)
                convergence_factor = self._convergence_factor(lat, lng, spacing)
                source_factor = self._source_influence(lat, lng, source_seeds, source_decay_m)
                distance_factor = self._distance_decay(i, j, radius)

                terrain = self._pseudo_terrain(lat, lng)
                terrain_center = self._pseudo_terrain(center_lat, center_lng)
                terrain_delta = min(1.0, abs(terrain - terrain_center) / 420.0)

                w_slope = float(weights.get("slope_factor", 0.24))
                w_convergence = float(weights.get("convergence_factor", 0.18))
                w_source = float(weights.get("source_influence", 0.26))
                w_distance = float(weights.get("distance_decay", 0.2))
                w_terrain = float(weights.get("terrain_delta", 0.12))

                static_susceptibility = self._clip01(
                    w_slope * slope_factor
                    + w_convergence * convergence_factor
                    + w_source * source_factor
                    + w_distance * distance_factor
                    + w_terrain * terrain_delta
                )

                flow_dx, flow_dy = self._downslope_vector(lat, lng)
                cell_static[(i, j)] = {
                    "lat": lat,
                    "lng": lng,
                    "slope": slope_factor,
                    "convergence": convergence_factor,
                    "source": source_factor,
                    "distance": distance_factor,
                    "terrain_delta": terrain_delta,
                    "static": static_susceptibility,
                    "flow_dx": flow_dx,
                    "flow_dy": flow_dy,
                }

        features: list[dict[str, Any]] = []
        eta_by_zone: list[dict[str, Any]] = []
        previous_mass: dict[tuple[int, int], float] = {key: 0.0 for key in cell_static}

        for step in range(steps):
            duration_hours = max((step + 1) * step_minutes / 60.0, 1.0 / 12.0)
            trigger_threshold_mm_per_hour = self._id_threshold(duration_hours)
            trigger_ratio = 0.0
            if rainfall_mm_per_hour is not None:
                trigger_ratio = rainfall_mm_per_hour / max(0.1, trigger_threshold_mm_per_hour)
            rain_trigger_factor = self._clip(0.55 + 0.5 * trigger_ratio, 0.55, 1.8)

            current_mass: dict[tuple[int, int], float] = {}
            high_count = 0
            for key, factors in cell_static.items():
                i, j = key
                local_static = float(factors["static"])

                up_i = i - int(round(float(factors["flow_dy"])))
                up_j = j - int(round(float(factors["flow_dx"])))
                advection_input = previous_mass.get((up_i, up_j), 0.0)

                neighborhood_values = []
                for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    neighborhood_values.append(previous_mass.get((i + di, j + dj), 0.0))
                diffusion_input = sum(neighborhood_values) / len(neighborhood_values)

                expansion = self._clip(0.65 + 0.11 * step, 0.65, 1.55)
                time_expansion_term = float(weights.get("time_expansion", 0.15)) * self._clip01(
                    step / max(1.0, float(steps - 1))
                )
                dam_break_term = float(weights.get("dam_break_factor", 0.1)) * self._clip(0.35 + 0.08 * step, 0.0, 1.0)
                dynamic_score = (
                    local_static * phase_factor * rainfall_multiplier * rain_trigger_factor * expansion
                    + advection_factor * advection_input
                    + diffusion_factor * diffusion_input
                    + memory_factor * previous_mass.get(key, 0.0)
                    + time_expansion_term
                    + dam_break_term
                )
                score = self._clip01(dynamic_score)
                current_mass[key] = score

                level = risk_to_level(score)
                if level == "high":
                    high_count += 1

                lat = float(factors["lat"])
                lng = float(factors["lng"])
                polygon = self._cell_polygon(lat, lng, spacing * 0.5)
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": [polygon]},
                        "properties": {
                            "time_step": step,
                            "eta_minutes": step * step_minutes,
                            "risk_score": round(score, 3),
                            "risk_level": level,
                            "slope_factor": round(float(factors["slope"]), 3),
                            "source_factor": round(float(factors["source"]), 3),
                        },
                    }
                )

            eta_by_zone.append(
                {
                    "time_step": step,
                    "eta_minutes": step * step_minutes,
                    "high_risk_cells": high_count,
                    "trigger_threshold_mm_per_hour": round(trigger_threshold_mm_per_hour, 2),
                    "rain_trigger_ratio": round(trigger_ratio, 3),
                }
            )
            previous_mass = current_mass

        affected_zone = self._affected_zone_polygon(features)
        confidence_note = (
            "Risk-oriented debris-flow simulation using terrain slope/convergence, marker seeds, "
            "rainfall trigger ratio, and stepwise advection-diffusion propagation."
        )

        feature_collection = {
            "type": "FeatureCollection",
            "features": features,
            "meta": {
                "scenario_id": scenario_id,
                "scenario_name": scenario.get("name", scenario_id),
                "event_phase": event_phase,
                "input_rainfall_level": rainfall_level,
                "rainfall_multiplier": round(rainfall_multiplier, 3),
                "realtime_rainfall": rainfall_snapshot,
                "simulation_steps": steps,
                "step_minutes": step_minutes,
                "source_seed_count": len(source_seeds),
                "confidence_note": confidence_note,
                "eta_by_zone": eta_by_zone,
                "affected_zone_polygon": affected_zone,
            },
        }
        feature_collection["risk_level_grid"] = feature_collection["features"]
        feature_collection["affected_zone_polygon"] = affected_zone
        feature_collection["eta_by_zone"] = eta_by_zone
        feature_collection["confidence_note"] = confidence_note
        return feature_collection

    def _build_source_seeds(self, center_lat: float, center_lng: float, scenario_id: str) -> list[SourceSeed]:
        seeds = [SourceSeed(lat=center_lat, lng=center_lng, weight=1.0)]
        try:
            observations = self.scenario_service.load_dataset(scenario_id, "observations")
        except Exception:
            observations = {}

        markers = observations.get("hazard_markers", []) if isinstance(observations, dict) else []
        if isinstance(markers, list):
            for marker in markers:
                if not isinstance(marker, dict):
                    continue
                lat = marker.get("lat")
                lng = marker.get("lng")
                if lat is None or lng is None:
                    continue
                severity = str(marker.get("severity", "medium"))
                seeds.append(SourceSeed(lat=float(lat), lng=float(lng), weight=self._severity_weight(severity)))
        return seeds

    def _severity_weight(self, severity: str) -> float:
        key = severity.strip().lower()
        if key == "critical":
            return 1.0
        if key == "high":
            return 0.85
        if key == "medium":
            return 0.65
        return 0.45

    def _source_influence(self, lat: float, lng: float, seeds: list[SourceSeed], decay_m: float) -> float:
        if not seeds:
            return 0.0
        aggregate = 0.0
        for seed in seeds:
            dist = self._haversine_meters(lat, lng, seed.lat, seed.lng)
            aggregate += seed.weight * math.exp(-dist / max(1.0, decay_m))
        return self._clip01(1.0 - math.exp(-aggregate))

    def _distance_decay(self, i: int, j: int, radius: int) -> float:
        denom = max(1.0, radius * math.sqrt(2.0))
        d = math.sqrt(i * i + j * j) / denom
        return self._clip01(1.0 - d)

    def _id_threshold(self, duration_hours: float) -> float:
        # Reference form: I = 11.6 * D^-0.7 (mm/h), used as a trigger proxy.
        i = 11.6 * (duration_hours ** -0.7)
        return self._clip(i, 4.0, 80.0)

    def _slope_factor(self, lat: float, lng: float) -> float:
        epsilon = 0.0008
        h = self._pseudo_terrain(lat, lng)
        hx = self._pseudo_terrain(lat, lng + epsilon)
        hy = self._pseudo_terrain(lat + epsilon, lng)
        grad_x = abs(hx - h) / epsilon
        grad_y = abs(hy - h) / epsilon
        grad = math.sqrt(grad_x * grad_x + grad_y * grad_y)
        return self._clip01(grad / 430000.0)

    def _convergence_factor(self, lat: float, lng: float, spacing: float) -> float:
        c = self._pseudo_terrain(lat, lng)
        n = self._pseudo_terrain(lat + spacing, lng)
        s = self._pseudo_terrain(lat - spacing, lng)
        e = self._pseudo_terrain(lat, lng + spacing)
        w = self._pseudo_terrain(lat, lng - spacing)

        # Positive for concave terrain where material tends to converge.
        laplacian = (n + s + e + w - 4.0 * c)
        return self._clip01((laplacian + 60.0) / 120.0)

    def _pseudo_terrain(self, lat: float, lng: float) -> float:
        return 1000 + 240 * math.sin(lat * 10) + 180 * math.cos(lng * 12) + 80 * math.sin((lat + lng) * 6)

    def _downslope_vector(self, lat: float, lng: float) -> tuple[float, float]:
        epsilon = 0.0008
        h = self._pseudo_terrain(lat, lng)
        hx = self._pseudo_terrain(lat, lng + epsilon)
        hy = self._pseudo_terrain(lat + epsilon, lng)
        grad_x = (hx - h) / epsilon
        grad_y = (hy - h) / epsilon
        norm = math.sqrt(grad_x * grad_x + grad_y * grad_y) or 1.0
        return (-grad_x / norm, -grad_y / norm)

    def _cell_polygon(self, lat: float, lng: float, half: float) -> list[list[float]]:
        return [
            [lng - half, lat - half],
            [lng + half, lat - half],
            [lng + half, lat + half],
            [lng - half, lat + half],
            [lng - half, lat - half],
        ]

    def _affected_zone_polygon(self, features: list[dict[str, Any]]) -> dict[str, Any]:
        high = [f for f in features if f["properties"]["risk_level"] == "high"]
        if not high:
            return {"type": "Polygon", "coordinates": [[]]}
        lats = []
        lngs = []
        for feature in high:
            ring = feature["geometry"]["coordinates"][0]
            for lng, lat in ring:
                lats.append(lat)
                lngs.append(lng)
        min_lat, max_lat = min(lats), max(lats)
        min_lng, max_lng = min(lngs), max(lngs)
        return {
            "type": "Polygon",
            "coordinates": [
                [
                    [min_lng, min_lat],
                    [max_lng, min_lat],
                    [max_lng, max_lat],
                    [min_lng, max_lat],
                    [min_lng, min_lat],
                ]
            ],
        }

    def _haversine_meters(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        r = 6371000.0
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        d_phi = math.radians(lat2 - lat1)
        d_lambda = math.radians(lng2 - lng1)
        a = (
            math.sin(d_phi / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
        )
        return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))

    def _clip(self, x: float, lo: float, hi: float) -> float:
        return max(lo, min(hi, x))

    def _clip01(self, x: float) -> float:
        return self._clip(x, 0.0, 1.0)
