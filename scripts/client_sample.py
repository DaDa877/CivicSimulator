from __future__ import annotations

import requests


BASE_URL = "http://localhost:8000"


def run_full_simulator() -> str:
    payload = {
        "reporter_channel_id": "demo-user-001",
        "address_text": "花蓮縣光復鄉馬太鞍溪下游",
        "incident_type": "barrier_lake",
        "note": "full simulator run sample",
        "scenario_id": "mataian_202509",
        "rainfall_level": "heavy",
        "event_phase": "evacuation",
        "auto_create_incident": True,
        "auto_match_resource_types": ["rescue_team", "evac_bus"],
        "wait_timeout_seconds": 25,
    }
    response = requests.post(f"{BASE_URL}/v1/simulator/run", json=payload, timeout=60)
    response.raise_for_status()
    data = response.json()

    print("report_id:", data["report"]["report_id"])
    print("simulation_id:", data["simulation"]["simulation_id"])
    print("simulation_status:", data["simulation"]["status"])
    print("incident_id:", data["incident"]["incident_id"] if data["incident"] else None)
    print("matched_resource_batches:", len(data["resource_matches"]))
    print("animation_url:", data["animation_url"])
    print("replay_url:", data["replay_url"])
    return data["simulation"]["simulation_id"]


def fetch_replay_and_csv(simulation_id: str) -> None:
    replay = requests.get(f"{BASE_URL}/v1/simulations/{simulation_id}/replay", timeout=10).json()
    csv_text = requests.get(f"{BASE_URL}/v1/simulations/{simulation_id}/hazard.csv", timeout=10).text
    print("replay steps:", len(replay["replay"]["steps"]))
    print("hazard.csv head:")
    print("\n".join(csv_text.splitlines()[:4]))


if __name__ == "__main__":
    sim_id = run_full_simulator()
    fetch_replay_and_csv(sim_id)

