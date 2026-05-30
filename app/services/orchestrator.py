from __future__ import annotations

import time
import uuid

from app.config import Settings
from app.models import (
    CreateIncidentRequest,
    CreateResourceRequest,
    CreateSimulationRequest,
    IncidentRecord,
    ReportInput,
    ReportRecord,
    ResourceMatchRecord,
    SimulatorRunRequest,
    SimulatorRunResponse,
    SimulationSummary,
    SimulationStatus,
    utc_now,
)
from app.services.geo import GeocodeService
from app.services.incident import IncidentService
from app.services.resource_match import ResourceMatchService
from app.services.route import RouteService
from app.services.simulation import SimulationService
from app.services.visualization import VisualizationService
from app.store import InMemoryStore


class SimulatorOrchestrator:
    def __init__(
        self,
        settings: Settings,
        store: InMemoryStore,
        geo_service: GeocodeService,
        simulation_service: SimulationService,
        route_service: RouteService,
        visualization_service: VisualizationService,
        incident_service: IncidentService,
        resource_match_service: ResourceMatchService,
    ) -> None:
        self.settings = settings
        self.store = store
        self.geo_service = geo_service
        self.simulation_service = simulation_service
        self.route_service = route_service
        self.visualization_service = visualization_service
        self.incident_service = incident_service
        self.resource_match_service = resource_match_service

    def run(self, payload: SimulatorRunRequest) -> SimulatorRunResponse:
        report_payload = ReportInput(
            reporter_channel_id=payload.reporter_channel_id,
            address_text=payload.address_text,
            incident_type=payload.incident_type,
            note=payload.note,
        )
        normalized = self.geo_service.geocode(payload.address_text)
        report = ReportRecord(
            report_id=f"rpt_{uuid.uuid4().hex[:10]}",
            created_at=utc_now(),
            input=report_payload,
            normalized=normalized,
            scenario_id=payload.scenario_id,
        )
        self.store.create_report(report)

        sim_record = self.store.create_simulation(report.report_id)
        self.simulation_service.start_job(
            sim_record.simulation_id,
            report,
            scenario_id=payload.scenario_id,
            event_phase=payload.event_phase,
            rainfall_level=payload.rainfall_level,
        )
        summary = self._wait_for_summary(
            sim_record.simulation_id,
            timeout_seconds=payload.wait_timeout_seconds,
            poll_seconds=payload.poll_interval_seconds,
        )

        hazard_ready = summary.status == SimulationStatus.done
        animation_url: str | None = None
        replay_url: str | None = None
        route_output = None
        incident: IncidentRecord | None = None
        matches: list[ResourceMatchRecord] = []
        message = summary.message

        sim_full = self.store.get_simulation(summary.simulation_id)
        if hazard_ready and sim_full and sim_full.artifacts.hazard_geojson:
            if not sim_full.artifacts.animation_file:
                filename = self.visualization_service.render_animation(summary.simulation_id, sim_full.artifacts.hazard_geojson)
                self.store.update_simulation(summary.simulation_id, artifacts={"animation_file": filename})
                sim_full = self.store.get_simulation(summary.simulation_id)
            if sim_full and sim_full.artifacts.animation_file:
                animation_url = f"{self.settings.base_url.rstrip('/')}/assets/{sim_full.artifacts.animation_file}"
                replay_url = f"{self.settings.base_url.rstrip('/')}/v1/simulations/{summary.simulation_id}/replay"

            route_output = self.route_service.build_route(report.normalized.lat, report.normalized.lng, sim_full.artifacts.hazard_geojson)
            self.store.update_simulation(summary.simulation_id, artifacts={"route_output": route_output})

            if payload.auto_create_incident:
                incident = self.incident_service.create_incident(
                    CreateIncidentRequest(
                        scenario_id=payload.scenario_id,
                        report_id=report.report_id,
                        incident_type=payload.incident_type,
                        severity="high",
                        lat=report.normalized.lat,
                        lng=report.normalized.lng,
                        address_text=payload.address_text,
                        description="Auto-created by simulator run pipeline",
                        tags=["simulator", payload.event_phase, payload.rainfall_level],
                    )
                )
                for resource_type in payload.auto_match_resource_types:
                    req = self.resource_match_service.create_request(
                        CreateResourceRequest(
                            scenario_id=payload.scenario_id,
                            incident_id=incident.incident_id,
                            resource_type=resource_type,
                            quantity=1,
                            urgency="high",
                            note="Auto-match from simulator run",
                        )
                    )
                    match = self.resource_match_service.auto_match(req)
                    matches.append(match)

            message = "simulation pipeline completed"

        return SimulatorRunResponse(
            report=report,
            simulation=summary,
            hazard_ready=hazard_ready,
            animation_url=animation_url,
            replay_url=replay_url,
            route=route_output,
            incident=incident,
            resource_matches=matches,
            message=message,
        )

    def _wait_for_summary(self, simulation_id: str, *, timeout_seconds: int, poll_seconds: float) -> SimulationSummary:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            sim = self.store.get_simulation(simulation_id)
            if sim is None:
                break
            summary = SimulationSummary(
                simulation_id=sim.simulation_id,
                report_id=sim.report_id,
                status=sim.status,
                created_at=sim.created_at,
                updated_at=sim.updated_at,
                message=sim.message,
            )
            if sim.status in {SimulationStatus.done, SimulationStatus.failed}:
                return summary
            time.sleep(poll_seconds)
        sim = self.store.get_simulation(simulation_id)
        if sim is None:
            raise ValueError("simulation missing")
        return SimulationSummary(
            simulation_id=sim.simulation_id,
            report_id=sim.report_id,
            status=sim.status,
            created_at=sim.created_at,
            updated_at=sim.updated_at,
            message=sim.message,
        )
