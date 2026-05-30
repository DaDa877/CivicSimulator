from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

from app.models import (
    IncidentRecord,
    IncidentStatus,
    ReportRecord,
    ResourceMatchRecord,
    ResourceRequestRecord,
    SimulationRecord,
    SimulationStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InMemoryStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reports: dict[str, ReportRecord] = {}
        self.simulations: dict[str, SimulationRecord] = {}
        self.incidents: dict[str, IncidentRecord] = {}
        self.resource_requests: dict[str, ResourceRequestRecord] = {}
        self.resource_matches: dict[str, ResourceMatchRecord] = {}
        self.line_state: dict[str, dict[str, str]] = {}

    def create_report(self, report: ReportRecord) -> ReportRecord:
        with self._lock:
            self.reports[report.report_id] = report
        return report

    def get_report(self, report_id: str) -> ReportRecord | None:
        return self.reports.get(report_id)

    def create_simulation(self, report_id: str) -> SimulationRecord:
        simulation_id = f"sim_{uuid.uuid4().hex[:10]}"
        record = SimulationRecord(simulation_id=simulation_id, report_id=report_id)
        with self._lock:
            self.simulations[simulation_id] = record
        return record

    def get_simulation(self, simulation_id: str) -> SimulationRecord | None:
        return self.simulations.get(simulation_id)

    def update_simulation(
        self,
        simulation_id: str,
        *,
        status: SimulationStatus | None = None,
        message: str | None = None,
        artifacts: dict | None = None,
    ) -> SimulationRecord | None:
        with self._lock:
            record = self.simulations.get(simulation_id)
            if record is None:
                return None
            if status is not None:
                record.status = status
            if message is not None:
                record.message = message
            if artifacts:
                current = record.artifacts.model_dump()
                current.update(artifacts)
                record.artifacts = record.artifacts.model_validate(current)
            record.updated_at = utc_now()
            self.simulations[simulation_id] = record
            return record

    def create_incident(self, incident: IncidentRecord) -> IncidentRecord:
        with self._lock:
            self.incidents[incident.incident_id] = incident
        return incident

    def get_incident(self, incident_id: str) -> IncidentRecord | None:
        return self.incidents.get(incident_id)

    def list_incidents(self, scenario_id: str | None = None) -> list[IncidentRecord]:
        items = list(self.incidents.values())
        if scenario_id:
            items = [x for x in items if x.scenario_id == scenario_id]
        return sorted(items, key=lambda x: x.created_at, reverse=True)

    def update_incident_status(self, incident_id: str, status: IncidentStatus) -> IncidentRecord | None:
        with self._lock:
            incident = self.incidents.get(incident_id)
            if incident is None:
                return None
            incident.status = status
            incident.updated_at = utc_now()
            self.incidents[incident_id] = incident
            return incident

    def create_resource_request(self, request: ResourceRequestRecord) -> ResourceRequestRecord:
        with self._lock:
            self.resource_requests[request.request_id] = request
        return request

    def get_resource_request(self, request_id: str) -> ResourceRequestRecord | None:
        return self.resource_requests.get(request_id)

    def create_resource_match(self, match: ResourceMatchRecord) -> ResourceMatchRecord:
        with self._lock:
            self.resource_matches[match.match_id] = match
        return match

    def list_resource_matches(self, incident_id: str) -> list[ResourceMatchRecord]:
        items = [x for x in self.resource_matches.values() if x.incident_id == incident_id]
        return sorted(items, key=lambda x: x.created_at, reverse=True)

    def set_line_state(self, user_id: str, state: dict[str, str]) -> None:
        with self._lock:
            self.line_state[user_id] = state

    def get_line_state(self, user_id: str) -> dict[str, str]:
        return self.line_state.get(user_id, {})

    def clear_line_state(self, user_id: str) -> None:
        with self._lock:
            self.line_state.pop(user_id, None)


store = InMemoryStore()

