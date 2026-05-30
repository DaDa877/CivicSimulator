from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any


# Tiny valid GIF payload (single-frame), used as an artifact placeholder for MVP.
MINIMAL_GIF_BASE64 = "R0lGODlhAQABAPAAAP///wAAACH5BAAAAAAALAAAAAABAAEAAAICRAEAOw=="


class VisualizationService:
    def __init__(self, assets_dir: Path) -> None:
        self.assets_dir = assets_dir
        self.assets_dir.mkdir(parents=True, exist_ok=True)

    def render_animation(self, simulation_id: str, hazard_geojson: dict[str, Any]) -> str:
        gif_filename = f"{simulation_id}.gif"
        gif_path = self.assets_dir / gif_filename
        gif_path.write_bytes(base64.b64decode(MINIMAL_GIF_BASE64))

        # Save replay metadata side-by-side for rich playback in simulator UI.
        meta_filename = f"{simulation_id}.frames.json"
        meta_path = self.assets_dir / meta_filename
        by_step: dict[int, dict[str, Any]] = {}
        for feature in hazard_geojson.get("features", []):
            step = int(feature.get("properties", {}).get("time_step", 0))
            state = by_step.setdefault(step, {"total": 0, "high": 0, "medium": 0, "low": 0, "features": []})
            level = feature.get("properties", {}).get("risk_level", "low")
            state["total"] += 1
            if level in {"high", "medium", "low"}:
                state[level] += 1
            state["features"].append(feature)
        meta_path.write_text(
            json.dumps({"simulation_id": simulation_id, "steps": by_step}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return gif_filename
