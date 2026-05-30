from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IncidentType(str, Enum):
    landslide = "landslide"
    flood = "flood"
    road_block = "road_block"
    barrier_lake = "barrier_lake"
    other = "other"


class IncidentSeverity(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class IncidentStatus(str, Enum):
    open = "open"
    triage = "triage"
    in_progress = "in_progress"
    resolved = "resolved"
    closed = "closed"


class GeocodeConfidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"
    unknown = "unknown"


class SimulationStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"


class ResourceType(str, Enum):
    rescue_team = "rescue_team"
    medical_kit = "medical_kit"
    excavator = "excavator"
    evac_bus = "evac_bus"
    drone = "drone"
    food_supply = "food_supply"


class ReportInput(BaseModel):
    reporter_channel_id: str = Field(..., min_length=1, max_length=128)
    address_text: str = Field(..., min_length=2, max_length=255)
    incident_type: IncidentType = IncidentType.landslide
    event_time: datetime = Field(default_factory=utc_now)
    note: str = Field(default="", max_length=500)


class ReportNormalized(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    geocode_confidence: GeocodeConfidence = GeocodeConfidence.unknown
    admin_area: str = ""
    source: str = "mock"


class ReportRecord(BaseModel):
    report_id: str
    created_at: datetime = Field(default_factory=utc_now)
    input: ReportInput
    normalized: ReportNormalized
    scenario_id: str = "mataian_202509"


class CreateSimulationRequest(BaseModel):
    report_id: str = Field(..., min_length=4)
    rainfall_level: str = Field(default="moderate", pattern="^(light|moderate|heavy)$")
    scenario_id: str = "mataian_202509"
    event_phase: str = Field(default="warning", pattern="^(watch|warning|evacuation)$")


class SimulationSummary(BaseModel):
    simulation_id: str
    report_id: str
    status: SimulationStatus
    created_at: datetime
    updated_at: datetime
    message: str = ""


class SimulationArtifacts(BaseModel):
    hazard_geojson: dict[str, Any] | None = None
    animation_file: str | None = None
    route_output: dict[str, Any] | None = None


class SimulationRecord(BaseModel):
    simulation_id: str
    report_id: str
    status: SimulationStatus = SimulationStatus.pending
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    message: str = "simulation accepted"
    artifacts: SimulationArtifacts = Field(default_factory=SimulationArtifacts)


class HazardResponse(BaseModel):
    simulation_id: str
    feature_collection: dict[str, Any]


class AnimationResponse(BaseModel):
    simulation_id: str
    animation_url: str
    format: str = "gif"


class RouteOutput(BaseModel):
    primary_route: dict[str, Any]
    alternate_routes: list[dict[str, Any]]
    unsafe_segments: list[dict[str, Any]]
    shelter_target: dict[str, Any]
    guidance: list[str]


class EvacuationRouteResponse(BaseModel):
    simulation_id: str
    route: RouteOutput


class StatusResponse(BaseModel):
    status: str = "ok"
    app: str
    version: str


class LineReply(BaseModel):
    user_id: str
    messages: list[str]
    report_id: str | None = None
    simulation_id: str | None = None


class LineWebhookResult(BaseModel):
    handled_events: int
    replies: list[LineReply]


class ScenarioOverview(BaseModel):
    scenario_id: str
    name: str
    event_date: str
    location: dict[str, Any]
    focus_functions: list[str]


class ScenarioDetailResponse(BaseModel):
    scenario: dict[str, Any]
    datasets: dict[str, Any]


class CreateIncidentRequest(BaseModel):
    scenario_id: str = "mataian_202509"
    report_id: str | None = None
    incident_type: IncidentType = IncidentType.landslide
    severity: IncidentSeverity = IncidentSeverity.medium
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    address_text: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=1000)
    tags: list[str] = Field(default_factory=list)


class IncidentRecord(BaseModel):
    incident_id: str
    scenario_id: str
    report_id: str | None = None
    incident_type: IncidentType
    severity: IncidentSeverity
    status: IncidentStatus = IncidentStatus.open
    lat: float
    lng: float
    address_text: str = ""
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class UpdateIncidentStatusRequest(BaseModel):
    status: IncidentStatus
    note: str = Field(default="", max_length=300)


class ListIncidentsResponse(BaseModel):
    items: list[IncidentRecord]
    total: int


class CreateResourceRequest(BaseModel):
    scenario_id: str = "mataian_202509"
    incident_id: str
    resource_type: ResourceType
    quantity: int = Field(default=1, ge=1, le=1000)
    urgency: str = Field(default="high", pattern="^(low|medium|high|critical)$")
    note: str = Field(default="", max_length=300)


class ResourceRequestRecord(BaseModel):
    request_id: str
    scenario_id: str
    incident_id: str
    resource_type: ResourceType
    quantity: int
    urgency: str
    note: str = ""
    created_at: datetime = Field(default_factory=utc_now)


class ResourceUnit(BaseModel):
    resource_id: str
    resource_type: ResourceType
    name: str
    owner: str = ""
    capacity: int = 0
    status: str = "available"
    lat: float
    lng: float


class ResourceMatchRecord(BaseModel):
    match_id: str
    scenario_id: str
    incident_id: str
    request_id: str
    matched_resources: list[ResourceUnit]
    rationale: str
    created_at: datetime = Field(default_factory=utc_now)


class ResourceMatchResponse(BaseModel):
    request: ResourceRequestRecord
    match: ResourceMatchRecord


class ListResourceMatchesResponse(BaseModel):
    items: list[ResourceMatchRecord]
    total: int


class SimulationReplayResponse(BaseModel):
    simulation_id: str
    replay: dict[str, Any]


class SimulatorRunRequest(BaseModel):
    reporter_channel_id: str = Field(default="simulator-ui", min_length=1, max_length=128)
    address_text: str = Field(..., min_length=2, max_length=255)
    incident_type: IncidentType = IncidentType.barrier_lake
    note: str = Field(default="", max_length=500)
    scenario_id: str = "mataian_202509"
    rainfall_level: str = Field(default="moderate", pattern="^(light|moderate|heavy)$")
    event_phase: str = Field(default="warning", pattern="^(watch|warning|evacuation)$")
    auto_create_incident: bool = True
    auto_match_resource_types: list[ResourceType] = Field(
        default_factory=lambda: [ResourceType.rescue_team, ResourceType.evac_bus]
    )
    wait_timeout_seconds: int = Field(default=20, ge=3, le=120)
    poll_interval_seconds: float = Field(default=0.35, ge=0.1, le=3.0)


class SimulatorRunResponse(BaseModel):
    report: ReportRecord
    simulation: SimulationSummary
    hazard_ready: bool
    animation_url: str | None = None
    replay_url: str | None = None
    route: RouteOutput | None = None
    incident: IncidentRecord | None = None
    resource_matches: list[ResourceMatchRecord] = Field(default_factory=list)
    message: str


class SimulatorPublicConfigResponse(BaseModel):
    google_maps_enabled: bool
    google_maps_api_key: str = ""
    google_maps_map_id: str = ""
    default_center: dict[str, float]
    default_zoom: int = 13
    scenario_id: str


class RealtimeRainfallResponse(BaseModel):
    lat: float
    lng: float
    provider: str
    enabled: bool
    status: str
    observed_at: str | None = None
    interval_seconds: int | None = None
    precipitation_mm: float | None = None
    rain_mm: float | None = None
    showers_mm: float | None = None
    cwa_pop_percent: float | None = None
    cwa_location_name: str | None = None
    rainfall_mm_per_hour: float | None = None
    rainfall_level: str | None = None
    note: str = ""


class WeatherForecastResponse(BaseModel):
    lat: float
    lng: float
    provider: str
    status: str
    timezone: str = ""
    daily: list[dict[str, Any]] = Field(default_factory=list)
    hourly_preview: list[dict[str, Any]] = Field(default_factory=list)
    note: str = ""


class TyphoonInfoResponse(BaseModel):
    provider: str
    status: str
    as_of: str | None = None
    active_count: int = 0
    items: list[dict[str, Any]] = Field(default_factory=list)
    note: str = ""


class ModularModulePayload(BaseModel):
    name: str
    result: dict[str, Any]


class ModularRealtimeResponse(BaseModel):
    lat: float
    lng: float
    selected_modules: list[str]
    modules: list[ModularModulePayload]


class ModularRunRequest(BaseModel):
    address_text: str = Field(..., min_length=2, max_length=255)
    modules: list[str] = Field(default_factory=lambda: ["recent_rainfall", "weather_forecast"])
    event_phase: str = Field(default="warning", pattern="^(watch|warning|evacuation)$")
    reporter_channel_id: str = Field(default="modular-ui", min_length=1, max_length=128)
    scenario_id: str = "mataian_202509"
    note: str = Field(default="", max_length=500)


class ModularRunResponse(BaseModel):
    report: ReportRecord
    selected_modules: list[str]
    modules: list[ModularModulePayload]
    simulation: SimulationSummary
    result_page_url: str
