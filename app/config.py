from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Landslide Response MVP"
    app_version: str = "0.1.0"
    base_url: str = "http://localhost:8000"

    line_channel_secret: str = ""
    line_channel_access_token: str = ""
    google_maps_api_key: str = ""
    google_maps_map_id: str = ""
    geocode_region: str = "tw"
    geocode_language: str = "zh-TW"
    realtime_rainfall_enabled: bool = False
    realtime_rainfall_provider: str = "open_meteo"
    realtime_rainfall_timeout_seconds: float = Field(default=6.0, ge=1.0, le=20.0)
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_timezone: str = "Asia/Taipei"
    cwa_api_base_url: str = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-C0032-001"
    cwa_typhoon_api_base_url: str = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/W-C0034-005"
    cwa_authorization: str = ""

    simulation_steps: int = Field(default=6, ge=3, le=24)
    simulation_step_minutes: int = Field(default=5, ge=1, le=60)
    grid_radius: int = Field(default=5, ge=3, le=10)
    grid_spacing_degrees: float = Field(default=0.0012, gt=0.0001, lt=0.01)

    assets_dir: Path = Path("assets")
    simulator_ui_dir: Path = Path("web/simulator")
    scenario_base_dir: Path = Path("data/scenarios")
    default_scenario_id: str = "mataian_202509"


@lru_cache
def get_settings() -> Settings:
    return Settings()
