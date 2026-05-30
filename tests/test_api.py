import base64
import hashlib
import hmac
import json
import time

from fastapi.testclient import TestClient

from app.main import app, line_service


client = TestClient(app)


def test_scenario_endpoints():
    resp = client.get("/v1/scenarios")
    assert resp.status_code == 200
    assert any(x["scenario_id"] == "mataian_202509" for x in resp.json())

    current = client.get("/v1/scenarios/current")
    assert current.status_code == 200
    payload = current.json()
    assert payload["scenario"]["scenario_id"] == "mataian_202509"
    assert "resources" in payload["datasets"]
    assert "observations" in payload["datasets"]


def test_simulator_public_config_endpoint():
    resp = client.get("/v1/simulator/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["scenario_id"] == "mataian_202509"
    assert "default_center" in data
    assert "google_maps_enabled" in data


def test_realtime_rainfall_endpoint_disabled_by_default():
    resp = client.get("/v1/realtime/rainfall?lat=23.6692&lng=121.4235")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["provider"] == "open_meteo"
    assert payload["enabled"] is False
    assert payload["status"] == "disabled"


def test_realtime_weather_typhoon_and_modules_endpoints():
    weather = client.get("/v1/realtime/weather?lat=23.6692&lng=121.4235&days=2")
    assert weather.status_code == 200
    weather_payload = weather.json()
    assert weather_payload["provider"] == "open_meteo_forecast"
    assert "daily" in weather_payload

    typhoon = client.get("/v1/realtime/typhoon")
    assert typhoon.status_code == 200
    typhoon_payload = typhoon.json()
    assert typhoon_payload["provider"] == "cwa_w_c0034_005"
    assert "items" in typhoon_payload

    modules = client.get(
        "/v1/realtime/modules?modules=recent_rainfall,weather_forecast,typhoon_info&lat=23.6692&lng=121.4235"
    )
    assert modules.status_code == 200
    module_payload = modules.json()
    assert len(module_payload["modules"]) == 3

    extended = client.get(
        "/v1/realtime/modules?modules=rain_trend_6h,flood_risk_index,landslide_risk_hint,temperature_risk,weather_alert_brief&lat=23.6692&lng=121.4235"
    )
    assert extended.status_code == 200
    ext_payload = extended.json()
    assert len(ext_payload["modules"]) == 5
    assert all(item["result"].get("status") != "unsupported" for item in ext_payload["modules"])


def test_results_page_served():
    resp = client.get("/simulator/results.html?simulation_id=sim_demo")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "馬太鞍溪土石流模擬結果" in resp.text


def test_modular_page_served():
    resp = client.get("/simulator/modular.html")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "防災積木模組工作台" in resp.text


def test_end_to_end_simulation_flow_and_exports():
    report_resp = client.post(
        "/v1/reports",
        json={
            "reporter_channel_id": "test-user",
            "address_text": "花蓮縣光復鄉馬太鞍溪下游",
            "incident_type": "landslide",
            "note": "unit test",
        },
    )
    assert report_resp.status_code == 201
    report = report_resp.json()

    sim_resp = client.post(
        "/v1/simulations",
        json={
            "report_id": report["report_id"],
            "rainfall_level": "moderate",
            "scenario_id": "mataian_202509",
            "event_phase": "warning",
        },
    )
    assert sim_resp.status_code == 202
    sim_id = sim_resp.json()["simulation_id"]

    status_payload = {}
    for _ in range(30):
        s = client.get(f"/v1/simulations/{sim_id}")
        assert s.status_code == 200
        status_payload = s.json()
        if status_payload["status"] == "done":
            break
        time.sleep(0.2)
    assert status_payload["status"] == "done"

    hazard_resp = client.get(f"/v1/simulations/{sim_id}/hazard")
    assert hazard_resp.status_code == 200
    hazard = hazard_resp.json()["feature_collection"]
    assert hazard["meta"]["scenario_id"] == "mataian_202509"
    assert len(hazard["features"]) > 0

    replay_resp = client.get(f"/v1/simulations/{sim_id}/replay")
    assert replay_resp.status_code == 200
    replay = replay_resp.json()["replay"]
    assert "steps" in replay

    csv_resp = client.get(f"/v1/simulations/{sim_id}/hazard.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "time_step" in csv_resp.text

    route_resp = client.get(f"/v1/simulations/{sim_id}/evacuation-route")
    assert route_resp.status_code == 200
    assert route_resp.json()["route"]["primary_route"]["geometry"]["type"] == "LineString"


def test_modular_run_endpoint():
    run_resp = client.post(
        "/v1/simulator/modular-run",
        json={
            "address_text": "花蓮縣光復鄉馬太鞍溪下游",
            "modules": ["recent_rainfall", "weather_forecast", "typhoon_info"],
            "event_phase": "warning",
            "note": "unit modular run",
        },
    )
    assert run_resp.status_code == 200
    payload = run_resp.json()
    assert payload["report"]["report_id"].startswith("rpt_")
    assert payload["simulation"]["simulation_id"].startswith("sim_")
    assert payload["result_page_url"].startswith("http")
    assert len(payload["modules"]) >= 2


def test_simulator_run_endpoint():
    run_resp = client.post(
        "/v1/simulator/run",
        json={
            "reporter_channel_id": "sim-ui",
            "address_text": "花蓮縣光復鄉馬太鞍溪下游",
            "incident_type": "barrier_lake",
            "scenario_id": "mataian_202509",
            "rainfall_level": "heavy",
            "event_phase": "evacuation",
            "auto_create_incident": True,
            "auto_match_resource_types": ["rescue_team", "evac_bus"],
            "wait_timeout_seconds": 25,
        },
    )
    assert run_resp.status_code == 200
    run = run_resp.json()
    assert run["simulation"]["simulation_id"].startswith("sim_")
    assert run["hazard_ready"] is True
    assert run["incident"]["incident_id"].startswith("inc_")
    assert len(run["resource_matches"]) >= 1
    assert run["replay_url"] is not None


def test_incident_resource_and_csv():
    inc_resp = client.post(
        "/v1/incidents",
        json={
            "scenario_id": "mataian_202509",
            "incident_type": "barrier_lake",
            "severity": "high",
            "lat": 23.6692,
            "lng": 121.4235,
            "address_text": "花蓮縣光復鄉馬太鞍溪下游",
            "description": "manual incident",
            "tags": ["river"],
        },
    )
    assert inc_resp.status_code == 201
    incident = inc_resp.json()
    incident_id = incident["incident_id"]

    match_resp = client.post(
        "/v1/resource-requests",
        json={
            "scenario_id": "mataian_202509",
            "incident_id": incident_id,
            "resource_type": "rescue_team",
            "quantity": 1,
            "urgency": "high",
            "note": "need team",
        },
    )
    assert match_resp.status_code == 201
    assert match_resp.json()["match"]["match_id"].startswith("mat_")

    list_resp = client.get(f"/v1/incidents/{incident_id}/resource-matches")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1

    csv_resp = client.get("/v1/incidents.csv?scenario_id=mataian_202509")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "incident_id" in csv_resp.text


def test_line_webhook_flow():
    def _signed_body(payload: dict) -> tuple[str, dict[str, str]]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        headers = {"Content-Type": "application/json"}
        secret = line_service.channel_secret
        if secret:
            digest = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).digest()
            headers["X-Line-Signature"] = base64.b64encode(digest).decode("utf-8")
        return body, headers

    start_payload = {
        "events": [{"type": "message", "source": {"userId": "U-123"}, "message": {"type": "text", "text": "通報"}}]
    }
    start_body, start_headers = _signed_body(start_payload)
    start_resp = client.post(
        "/v1/line/webhook",
        data=start_body,
        headers=start_headers,
    )
    assert start_resp.status_code == 200
    joined = "".join(start_resp.json()["replies"][0]["messages"])
    assert "請輸入災害發生地址" in joined

    address_payload = {
        "events": [
            {
                "type": "message",
                "source": {"userId": "U-123"},
                "message": {"type": "text", "text": "花蓮縣光復鄉馬太鞍溪下游"},
            }
        ]
    }
    address_body, address_headers = _signed_body(address_payload)
    address_resp = client.post(
        "/v1/line/webhook",
        data=address_body,
        headers=address_headers,
    )
    assert address_resp.status_code == 200
    reply = address_resp.json()["replies"][0]
    assert reply["report_id"].startswith("rpt_")
    assert reply["simulation_id"].startswith("sim_")
    assert any("/simulator/results.html?simulation_id=" in msg for msg in reply["messages"])
