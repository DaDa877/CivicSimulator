from __future__ import annotations

import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import app
from app.models import (
    CreateSimulationRequest,
    SimulationReplayResponse,
    SimulatorRunRequest,
    SimulatorRunResponse,
    EvacuationRouteResponse,
    SimulatorPublicConfigResponse,
    IncidentRecord,
    CreateIncidentRequest,
    CreateResourceRequest,
    ReportInput,
    ReportRecord,
    ResourceMatchResponse,
    ScenarioDetailResponse,
    SimulationSummary,
)


def write_openapi() -> None:
    spec = app.openapi()
    (ROOT / "docs").mkdir(parents=True, exist_ok=True)
    with (ROOT / "docs" / "openapi.json").open("w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    with (ROOT / "docs" / "openapi.yaml").open("w", encoding="utf-8") as f:
        yaml.safe_dump(spec, f, sort_keys=False, allow_unicode=True)


def write_schemas() -> None:
    schema_dir = ROOT / "docs" / "schemas"
    schema_dir.mkdir(parents=True, exist_ok=True)
    models = {
        "ReportInput": ReportInput,
        "ReportRecord": ReportRecord,
        "CreateSimulationRequest": CreateSimulationRequest,
        "SimulationSummary": SimulationSummary,
        "EvacuationRouteResponse": EvacuationRouteResponse,
        "CreateIncidentRequest": CreateIncidentRequest,
        "IncidentRecord": IncidentRecord,
        "CreateResourceRequest": CreateResourceRequest,
        "ResourceMatchResponse": ResourceMatchResponse,
        "ScenarioDetailResponse": ScenarioDetailResponse,
        "SimulatorRunRequest": SimulatorRunRequest,
        "SimulatorRunResponse": SimulatorRunResponse,
        "SimulationReplayResponse": SimulationReplayResponse,
        "SimulatorPublicConfigResponse": SimulatorPublicConfigResponse,
    }
    for name, model in models.items():
        path = schema_dir / f"{name}.schema.json"
        with path.open("w", encoding="utf-8") as f:
            json.dump(model.model_json_schema(), f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    write_openapi()
    write_schemas()
    print("Generated docs/openapi.json, docs/openapi.yaml and docs/schemas/*.schema.json")
