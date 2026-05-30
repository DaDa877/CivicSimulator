from __future__ import annotations

import csv
import json
import uuid
from io import StringIO
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.models import (
    AnimationResponse,
    CreateIncidentRequest,
    CreateResourceRequest,
    CreateSimulationRequest,
    EvacuationRouteResponse,
    HazardResponse,
    IncidentRecord,
    IncidentType,
    LineReply,
    LineWebhookResult,
    ListIncidentsResponse,
    ListResourceMatchesResponse,
    ModularRealtimeResponse,
    ModularRunRequest,
    ModularRunResponse,
    ModularModulePayload,
    ReportInput,
    ReportRecord,
    TyphoonInfoResponse,
    WeatherForecastResponse,
    ResourceMatchResponse,
    ScenarioDetailResponse,
    ScenarioOverview,
    RealtimeRainfallResponse,
    SimulationReplayResponse,
    SimulatorRunRequest,
    SimulatorRunResponse,
    SimulatorPublicConfigResponse,
    SimulationSummary,
    StatusResponse,
    UpdateIncidentStatusRequest,
    utc_now,
)
from app.services.geo import GeocodeService
from app.services.incident import IncidentService
from app.services.line_bot import LineBotService
from app.services.line_messaging import LineMessagingService
from app.services.orchestrator import SimulatorOrchestrator
from app.services.realtime_module import RealtimeModuleService
from app.services.resource_match import ResourceMatchService
from app.services.realtime_rainfall import RealtimeRainfallService
from app.services.route import RouteService
from app.services.scenario import ScenarioService
from app.services.simulation import SimulationService
from app.services.visualization import VisualizationService
from app.store import store

settings = get_settings()
settings.assets_dir.mkdir(parents=True, exist_ok=True)
settings.simulator_ui_dir.mkdir(parents=True, exist_ok=True)

app = FastAPI(title=settings.app_name, version=settings.app_version)
app.mount("/assets", StaticFiles(directory=settings.assets_dir), name="assets")
app.mount("/simulator", StaticFiles(directory=settings.simulator_ui_dir, html=True), name="simulator_ui")

scenario_service = ScenarioService(settings)
geo_service = GeocodeService(settings)
rainfall_service = RealtimeRainfallService(settings)
realtime_module_service = RealtimeModuleService(settings, rainfall_service)
sim_service = SimulationService(settings, store, scenario_service, rainfall_service)
route_service = RouteService()
visual_service = VisualizationService(settings.assets_dir)
line_service = LineBotService(store, settings.line_channel_secret)
line_messaging_service = LineMessagingService(settings.line_channel_access_token)
incident_service = IncidentService(store)
resource_match_service = ResourceMatchService(store, scenario_service)
orchestrator = SimulatorOrchestrator(
    settings=settings,
    store=store,
    geo_service=geo_service,
    simulation_service=sim_service,
    route_service=route_service,
    visualization_service=visual_service,
    incident_service=incident_service,
    resource_match_service=resource_match_service,
)


def simulation_to_summary(simulation_id: str) -> SimulationSummary:
    sim = store.get_simulation(simulation_id)
    if sim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="simulation not found")
    return SimulationSummary(
        simulation_id=sim.simulation_id,
        report_id=sim.report_id,
        status=sim.status,
        created_at=sim.created_at,
        updated_at=sim.updated_at,
        message=sim.message,
    )


def incident_or_404(incident_id: str) -> IncidentRecord:
    incident = store.get_incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="incident not found")
    return incident


def _centroid_from_polygon(ring: list[list[float]]) -> tuple[float, float]:
    if not ring:
        return (0.0, 0.0)
    lngs = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    return (sum(lngs) / len(lngs), sum(lats) / len(lats))


def _build_hazard_csv(hazard_fc: dict[str, Any]) -> str:
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["time_step", "eta_minutes", "risk_level", "risk_score", "centroid_lng", "centroid_lat"])
    for feature in hazard_fc.get("features", []):
        props = feature.get("properties", {})
        ring = feature.get("geometry", {}).get("coordinates", [[]])[0]
        centroid_lng, centroid_lat = _centroid_from_polygon(ring)
        writer.writerow(
            [
                props.get("time_step"),
                props.get("eta_minutes"),
                props.get("risk_level"),
                props.get("risk_score"),
                round(centroid_lng, 6),
                round(centroid_lat, 6),
            ]
        )
    return buffer.getvalue()


@app.get("/healthz", response_model=StatusResponse)
def healthz() -> StatusResponse:
    return StatusResponse(status="ok", app=settings.app_name, version=settings.app_version)


@app.get("/v1/scenarios", response_model=list[ScenarioOverview])
def list_scenarios() -> list[ScenarioOverview]:
    items: list[ScenarioOverview] = []
    for scenario_id in scenario_service.list_scenarios():
        data = scenario_service.load_scenario(scenario_id)
        items.append(
            ScenarioOverview(
                scenario_id=data["scenario_id"],
                name=data["name"],
                event_date=data["event_date"],
                location=data["location"],
                focus_functions=data["focus_functions"],
            )
        )
    return items


@app.get("/v1/scenarios/current", response_model=ScenarioDetailResponse)
def get_current_scenario() -> ScenarioDetailResponse:
    sid = settings.default_scenario_id
    return ScenarioDetailResponse(
        scenario=scenario_service.load_scenario(sid),
        datasets=scenario_service.get_current_datasets(),
    )


@app.get("/v1/simulator/config", response_model=SimulatorPublicConfigResponse)
def get_simulator_public_config() -> SimulatorPublicConfigResponse:
    sid = settings.default_scenario_id
    scenario = scenario_service.load_scenario(sid)
    location = scenario.get("location", {})
    center_lat = float(location.get("center_lat", 23.6692))
    center_lng = float(location.get("center_lng", 121.4235))
    return SimulatorPublicConfigResponse(
        google_maps_enabled=bool(settings.google_maps_api_key),
        google_maps_api_key=settings.google_maps_api_key,
        google_maps_map_id=settings.google_maps_map_id,
        default_center={"lat": center_lat, "lng": center_lng},
        default_zoom=13,
        scenario_id=sid,
    )


@app.get("/v1/scenarios/{scenario_id}", response_model=ScenarioDetailResponse)
def get_scenario_detail(scenario_id: str) -> ScenarioDetailResponse:
    try:
        scenario = scenario_service.load_scenario(scenario_id)
        datasets = {
            "resources": scenario_service.load_dataset(scenario_id, "resources"),
            "observations": scenario_service.load_dataset(scenario_id, "observations"),
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ScenarioDetailResponse(scenario=scenario, datasets=datasets)


@app.post("/v1/reports", response_model=ReportRecord, status_code=status.HTTP_201_CREATED)
def create_report(payload: ReportInput) -> ReportRecord:
    normalized = geo_service.geocode(payload.address_text)
    report = ReportRecord(
        report_id=f"rpt_{uuid.uuid4().hex[:10]}",
        created_at=utc_now(),
        input=payload,
        normalized=normalized,
        scenario_id=settings.default_scenario_id,
    )
    return store.create_report(report)


@app.post("/v1/simulations", response_model=SimulationSummary, status_code=status.HTTP_202_ACCEPTED)
def start_simulation(payload: CreateSimulationRequest) -> SimulationSummary:
    report = store.get_report(payload.report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="report not found")
    simulation = store.create_simulation(report.report_id)
    sim_service.start_job(
        simulation.simulation_id,
        report,
        scenario_id=payload.scenario_id,
        event_phase=payload.event_phase,
        rainfall_level=payload.rainfall_level,
    )
    return simulation_to_summary(simulation.simulation_id)


@app.get("/v1/realtime/rainfall", response_model=RealtimeRainfallResponse)
def get_realtime_rainfall(lat: float, lng: float) -> RealtimeRainfallResponse:
    snapshot = rainfall_service.get_snapshot(lat, lng)
    return RealtimeRainfallResponse(**snapshot)


@app.get("/v1/realtime/weather", response_model=WeatherForecastResponse)
def get_realtime_weather(lat: float, lng: float, days: int = 3) -> WeatherForecastResponse:
    forecast = realtime_module_service.get_weather_forecast(lat, lng, days=days)
    return WeatherForecastResponse(**forecast)


@app.get("/v1/realtime/typhoon", response_model=TyphoonInfoResponse)
def get_realtime_typhoon() -> TyphoonInfoResponse:
    payload = realtime_module_service.get_typhoon_info()
    return TyphoonInfoResponse(**payload)


@app.get("/v1/realtime/modules", response_model=ModularRealtimeResponse)
def get_realtime_modules(modules: str, lat: float, lng: float) -> ModularRealtimeResponse:
    selected = [x.strip() for x in modules.split(",") if x.strip()]
    records = realtime_module_service.get_modules(selected, lat, lng)
    payload = [ModularModulePayload(**item) for item in records]
    return ModularRealtimeResponse(lat=lat, lng=lng, selected_modules=selected, modules=payload)


@app.get("/v1/simulations/{simulation_id}", response_model=SimulationSummary)
def get_simulation_summary(simulation_id: str) -> SimulationSummary:
    return simulation_to_summary(simulation_id)


@app.get("/v1/simulations/{simulation_id}/hazard", response_model=HazardResponse)
def get_simulation_hazard(simulation_id: str) -> HazardResponse:
    sim = store.get_simulation(simulation_id)
    if sim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="simulation not found")
    if sim.artifacts.hazard_geojson is None:
        if sim.status == "failed":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=sim.message)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="simulation result not ready")
    return HazardResponse(simulation_id=simulation_id, feature_collection=sim.artifacts.hazard_geojson)


@app.get("/v1/simulations/{simulation_id}/hazard.csv")
def get_simulation_hazard_csv(simulation_id: str) -> Response:
    sim = store.get_simulation(simulation_id)
    if sim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="simulation not found")
    if sim.artifacts.hazard_geojson is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="simulation result not ready")
    content = _build_hazard_csv(sim.artifacts.hazard_geojson)
    return Response(content=content, media_type="text/csv")


@app.get("/v1/simulations/{simulation_id}/replay", response_model=SimulationReplayResponse)
def get_simulation_replay(simulation_id: str) -> SimulationReplayResponse:
    sim = store.get_simulation(simulation_id)
    if sim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="simulation not found")
    if sim.artifacts.hazard_geojson is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="simulation result not ready")

    frame_path = settings.assets_dir / f"{simulation_id}.frames.json"
    if not frame_path.exists():
        visual_service.render_animation(simulation_id, sim.artifacts.hazard_geojson)
    replay = json.loads(frame_path.read_text(encoding="utf-8"))
    return SimulationReplayResponse(simulation_id=simulation_id, replay=replay)


@app.get("/v1/simulations/{simulation_id}/animation", response_model=AnimationResponse)
def get_simulation_animation(simulation_id: str) -> AnimationResponse:
    sim = store.get_simulation(simulation_id)
    if sim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="simulation not found")
    if sim.artifacts.hazard_geojson is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="simulation result not ready")

    filename = sim.artifacts.animation_file
    if not filename:
        filename = visual_service.render_animation(simulation_id, sim.artifacts.hazard_geojson)
        store.update_simulation(simulation_id, artifacts={"animation_file": filename})
    return AnimationResponse(
        simulation_id=simulation_id,
        animation_url=f"{settings.base_url.rstrip('/')}/assets/{filename}",
        format="gif",
    )


@app.get("/v1/simulations/{simulation_id}/evacuation-route", response_model=EvacuationRouteResponse)
def get_simulation_route(simulation_id: str) -> EvacuationRouteResponse:
    sim = store.get_simulation(simulation_id)
    if sim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="simulation not found")
    report = store.get_report(sim.report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="report not found")
    if sim.artifacts.hazard_geojson is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="simulation result not ready")

    route_payload = sim.artifacts.route_output
    if route_payload is None:
        route_payload = route_service.build_route(report.normalized.lat, report.normalized.lng, sim.artifacts.hazard_geojson)
        store.update_simulation(simulation_id, artifacts={"route_output": route_payload})
    return EvacuationRouteResponse(simulation_id=simulation_id, route=route_payload)


@app.post("/v1/simulator/run", response_model=SimulatorRunResponse)
def run_simulator(payload: SimulatorRunRequest) -> SimulatorRunResponse:
    return orchestrator.run(payload)


@app.post("/v1/simulator/modular-run", response_model=ModularRunResponse)
def run_modular_simulator(payload: ModularRunRequest) -> ModularRunResponse:
    report_payload = ReportInput(
        reporter_channel_id=payload.reporter_channel_id,
        address_text=payload.address_text,
        incident_type=IncidentType.landslide,
        note=payload.note or "modular simulator run",
    )
    report = create_report(report_payload)
    module_records = realtime_module_service.get_modules(payload.modules, report.normalized.lat, report.normalized.lng)
    inferred_rainfall = realtime_module_service.infer_rainfall_level(module_records, fallback="moderate")

    sim = start_simulation(
        CreateSimulationRequest(
            report_id=report.report_id,
            rainfall_level=inferred_rainfall,
            scenario_id=payload.scenario_id,
            event_phase=payload.event_phase,
        )
    )
    module_payload = [ModularModulePayload(**item) for item in module_records]
    result_page_url = f"{settings.base_url.rstrip('/')}/simulator/results.html?simulation_id={sim.simulation_id}"
    return ModularRunResponse(
        report=report,
        selected_modules=payload.modules,
        modules=module_payload,
        simulation=sim,
        result_page_url=result_page_url,
    )


@app.post("/v1/incidents", response_model=IncidentRecord, status_code=status.HTTP_201_CREATED)
def create_incident(payload: CreateIncidentRequest) -> IncidentRecord:
    return incident_service.create_incident(payload)


@app.get("/v1/incidents", response_model=ListIncidentsResponse)
def list_incidents(scenario_id: str | None = Query(default=None)) -> ListIncidentsResponse:
    items = store.list_incidents(scenario_id=scenario_id)
    return ListIncidentsResponse(items=items, total=len(items))


@app.get("/v1/incidents.csv")
def export_incidents_csv(scenario_id: str | None = Query(default=None)) -> Response:
    items = store.list_incidents(scenario_id=scenario_id)
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["incident_id", "scenario_id", "type", "severity", "status", "lat", "lng", "created_at", "description"])
    for item in items:
        writer.writerow(
            [
                item.incident_id,
                item.scenario_id,
                item.incident_type,
                item.severity,
                item.status,
                item.lat,
                item.lng,
                item.created_at.isoformat(),
                item.description,
            ]
        )
    return Response(content=buffer.getvalue(), media_type="text/csv")


@app.get("/v1/incidents/{incident_id}", response_model=IncidentRecord)
def get_incident(incident_id: str) -> IncidentRecord:
    return incident_or_404(incident_id)


@app.patch("/v1/incidents/{incident_id}/status", response_model=IncidentRecord)
def update_incident_status(incident_id: str, payload: UpdateIncidentStatusRequest) -> IncidentRecord:
    record = incident_service.update_incident_status(incident_id, payload)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="incident not found")
    return record


@app.post("/v1/resource-requests", response_model=ResourceMatchResponse, status_code=status.HTTP_201_CREATED)
def create_resource_request(payload: CreateResourceRequest) -> ResourceMatchResponse:
    incident_or_404(payload.incident_id)
    request_record = resource_match_service.create_request(payload)
    match_record = resource_match_service.auto_match(request_record)
    return ResourceMatchResponse(request=request_record, match=match_record)


@app.get("/v1/incidents/{incident_id}/resource-matches", response_model=ListResourceMatchesResponse)
def list_resource_matches(incident_id: str) -> ListResourceMatchesResponse:
    incident_or_404(incident_id)
    items = store.list_resource_matches(incident_id)
    return ListResourceMatchesResponse(items=items, total=len(items))


@app.post("/v1/line/webhook", response_model=LineWebhookResult)
async def line_webhook(
    request: Request,
    x_line_signature: str | None = Header(default=None, alias="X-Line-Signature"),
) -> LineWebhookResult:
    body_bytes = await request.body()
    if not line_service.verify_signature(body_bytes, x_line_signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid signature")

    try:
        body: dict[str, Any] = json.loads(body_bytes.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid json payload") from exc

    events = body.get("events", [])
    if not isinstance(events, list):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid line payload")

    replies: list[LineReply] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") != "message":
            continue

        source = event.get("source", {})
        user_id = source.get("userId") or source.get("groupId") or f"anon_{uuid.uuid4().hex[:8]}"

        message = event.get("message", {})
        if message.get("type") != "text":
            continue

        text = str(message.get("text", "")).strip()
        reply_token = event.get("replyToken")
        state = store.get_line_state(user_id)

        report_id: str | None = None
        simulation_id: str | None = None

        if text in {"通報", "災情通報", "report", "REPORT"}:
            store.set_line_state(user_id, {"stage": "awaiting_address"})
            outgoing_texts = [
                "已收到災情通報請求。",
                "請輸入災害發生地址（例如：花蓮縣光復鄉馬太鞍溪下游）。",
            ]
        elif state.get("stage") == "awaiting_address" and text:
            store.clear_line_state(user_id)
            report_payload = ReportInput(
                reporter_channel_id=user_id,
                address_text=text,
                incident_type=IncidentType.landslide,
                note="LINE webhook submission",
            )
            report = create_report(report_payload)
            sim = start_simulation(
                CreateSimulationRequest(
                    report_id=report.report_id,
                    rainfall_level="moderate",
                    scenario_id=settings.default_scenario_id,
                    event_phase="warning",
                )
            )
            report_id = report.report_id
            simulation_id = sim.simulation_id
            public_base = settings.base_url.rstrip("/")
            result_url = f"{public_base}/simulator/results.html?simulation_id={sim.simulation_id}"
            outgoing_texts = [
                f"已受理通報位置：{text}",
                f"模擬任務已建立（編號：{sim.simulation_id}）。",
                f"查看模擬結果（地圖版）：{result_url}",
                f"狀態 JSON：{public_base}/v1/simulations/{sim.simulation_id}",
            ]
        else:
            outgoing_texts = ["請先輸入「通報」，系統會引導你輸入地址。"]
        replies.append(
            LineReply(
                user_id=user_id,
                report_id=report_id,
                simulation_id=simulation_id,
                messages=outgoing_texts,
            )
        )

        if reply_token and line_messaging_service.enabled:
            try:
                line_messaging_service.reply_texts(reply_token, outgoing_texts)
            except Exception as exc:
                # Keep returning 200 to avoid LINE webhook retries.
                print(f"[LINE_REPLY_ERROR] {type(exc).__name__}: {exc}")

    return LineWebhookResult(handled_events=len(events), replies=replies)


@app.get("/", include_in_schema=False)
def root() -> Response:
    content = "Simulator ready. Visit /docs for API and /simulator for full web simulator."
    return Response(content=content, media_type="text/plain")

