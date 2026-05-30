from __future__ import annotations

import math
import uuid

from app.models import (
    CreateResourceRequest,
    ResourceMatchRecord,
    ResourceRequestRecord,
    ResourceType,
    ResourceUnit,
    utc_now,
)
from app.services.scenario import ScenarioService
from app.store import InMemoryStore


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    dx = (lat1 - lat2) * 111.0
    dy = (lng1 - lng2) * 101.0
    return math.sqrt(dx * dx + dy * dy)


class ResourceMatchService:
    def __init__(self, store: InMemoryStore, scenario_service: ScenarioService) -> None:
        self.store = store
        self.scenario_service = scenario_service

    def create_request(self, payload: CreateResourceRequest) -> ResourceRequestRecord:
        record = ResourceRequestRecord(
            request_id=f"req_{uuid.uuid4().hex[:10]}",
            scenario_id=payload.scenario_id,
            incident_id=payload.incident_id,
            resource_type=payload.resource_type,
            quantity=payload.quantity,
            urgency=payload.urgency,
            note=payload.note,
            created_at=utc_now(),
        )
        return self.store.create_resource_request(record)

    def auto_match(self, request: ResourceRequestRecord) -> ResourceMatchRecord:
        incident = self.store.get_incident(request.incident_id)
        if incident is None:
            raise ValueError("incident not found")

        resources_payload = self.scenario_service.load_dataset(request.scenario_id, "resources")
        inventory = resources_payload.get("resource_inventory", [])

        candidates: list[ResourceUnit] = []
        for item in inventory:
            status = str(item.get("status", "unknown"))
            item_type = str(item.get("resource_type", ""))
            if status != "available":
                continue
            if item_type != request.resource_type.value:
                continue
            unit = ResourceUnit(
                resource_id=item.get("resource_id", ""),
                resource_type=ResourceType(item_type),
                name=item.get("name", ""),
                owner=item.get("owner", ""),
                capacity=int(item.get("capacity", 0)),
                status=status,
                lat=float(item.get("lat", 0.0)),
                lng=float(item.get("lng", 0.0)),
            )
            candidates.append(unit)

        ranked = sorted(candidates, key=lambda x: distance_km(incident.lat, incident.lng, x.lat, x.lng))
        matched = ranked[: max(1, min(request.quantity, len(ranked)))]

        rationale = (
            "matched by resource_type availability and nearest distance to incident location within Mataian scenario"
        )
        record = ResourceMatchRecord(
            match_id=f"mat_{uuid.uuid4().hex[:10]}",
            scenario_id=request.scenario_id,
            incident_id=request.incident_id,
            request_id=request.request_id,
            matched_resources=matched,
            rationale=rationale,
            created_at=utc_now(),
        )
        return self.store.create_resource_match(record)

