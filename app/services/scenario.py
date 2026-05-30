from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import Settings


class ScenarioService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @lru_cache
    def load_scenario(self, scenario_id: str) -> dict[str, Any]:
        path = self.settings.scenario_base_dir / scenario_id / "scenario.json"
        if not path.exists():
            raise FileNotFoundError(f"scenario not found: {scenario_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    @lru_cache
    def load_dataset(self, scenario_id: str, dataset: str) -> dict[str, Any]:
        valid = {"resources": "resources.json", "observations": "observations.json"}
        if dataset not in valid:
            raise ValueError(f"unsupported dataset: {dataset}")
        path = self.settings.scenario_base_dir / scenario_id / valid[dataset]
        if not path.exists():
            raise FileNotFoundError(f"dataset not found: {dataset}")
        return json.loads(path.read_text(encoding="utf-8"))

    def get_current_scenario(self) -> dict[str, Any]:
        return self.load_scenario(self.settings.default_scenario_id)

    def get_current_datasets(self) -> dict[str, Any]:
        sid = self.settings.default_scenario_id
        return {
            "resources": self.load_dataset(sid, "resources"),
            "observations": self.load_dataset(sid, "observations"),
        }

    def list_scenarios(self) -> list[str]:
        base: Path = self.settings.scenario_base_dir
        if not base.exists():
            return []
        return sorted([x.name for x in base.iterdir() if x.is_dir()])

