from __future__ import annotations

import uuid

from app.models import CreateIncidentRequest, IncidentRecord, IncidentStatus, UpdateIncidentStatusRequest, utc_now
from app.store import InMemoryStore


class IncidentService:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def create_incident(self, payload: CreateIncidentRequest) -> IncidentRecord:
        incident = IncidentRecord(
            incident_id=f"inc_{uuid.uuid4().hex[:10]}",
            scenario_id=payload.scenario_id,
            report_id=payload.report_id,
            incident_type=payload.incident_type,
            severity=payload.severity,
            status=IncidentStatus.open,
            lat=payload.lat,
            lng=payload.lng,
            address_text=payload.address_text,
            description=payload.description,
            tags=payload.tags,
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        return self.store.create_incident(incident)

    def update_incident_status(self, incident_id: str, payload: UpdateIncidentStatusRequest) -> IncidentRecord | None:
        return self.store.update_incident_status(incident_id, payload.status)

